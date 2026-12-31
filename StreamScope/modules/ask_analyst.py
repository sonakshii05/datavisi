from __future__ import annotations

import re
from typing import Callable

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


COUNTRY_ALIASES: dict[str, str] = {
    "indian": "India",
    "india": "India",
    "american": "United States",
    "usa": "United States",
    "u.s.a": "United States",
    "u.s.": "United States",
    "united states": "United States",
    "british": "United Kingdom",
    "u.k.": "United Kingdom",
    "united kingdom": "United Kingdom",
    "korean": "South Korea",
    "south korean": "South Korea",
    "south korea": "South Korea",
    "japanese": "Japan",
    "japan": "Japan",
    "canadian": "Canada",
    "canada": "Canada",
    "french": "France",
    "france": "France",
    "spanish": "Spain",
    "spain": "Spain",
    "german": "Germany",
    "germany": "Germany",
    "australian": "Australia",
    "australia": "Australia",
    "chinese": "China",
    "china": "China",
    "turkish": "Turkey",
    "turkey": "Turkey",
    "brazilian": "Brazil",
    "brazil": "Brazil",
    "mexican": "Mexico",
    "mexico": "Mexico",
    "italian": "Italy",
    "italy": "Italy",
    "nigerian": "Nigeria",
    "nigeria": "Nigeria",
    "pakistani": "Pakistan",
    "pakistan": "Pakistan",
}

PLATFORM_ALIASES: dict[str, str] = {
    "amazon prime video": "Amazon Prime Video",
    "amazon prime": "Amazon Prime Video",
    "prime video": "Amazon Prime Video",
    "amazon": "Amazon Prime Video",
    "prime": "Amazon Prime Video",
    "disney+ hotstar": "Disney+",
    "disney plus": "Disney+",
    "disney+": "Disney+",
    "disney": "Disney+",
    "k-drama": "K-Drama",
    "k drama": "K-Drama",
    "kdramas": "K-Drama",
    "kdrama": "K-Drama",
    "korean drama": "K-Drama",
    "korean dramas": "K-Drama",
    "netflix": "Netflix",
    "imdb": "IMDb",
}

GENRE_ALIASES: list[tuple[str, str]] = [
    ("science fiction", "sci-fi"),
    ("stand-up", "stand-up"),
    ("documentaries", "documentary"),
    ("documentary", "documentary"),
    ("docuseries", "docuseries"),
    ("comedies", "comedy"),
    ("comedy", "comedy"),
    ("thrillers", "thriller"),
    ("thriller", "thriller"),
    ("romances", "romance"),
    ("romantic", "romance"),
    ("romance", "romance"),
    ("dramas", "drama"),
    ("drama", "drama"),
    ("action", "action"),
    ("horror", "horror"),
    ("crime", "crime"),
    ("sci-fi", "sci-fi"),
    ("animation", "animation"),
    ("animated", "animation"),
    ("anime", "anime"),
    ("family", "family"),
    ("fantasy", "fantasy"),
    ("mystery", "mystery"),
    ("adventure", "adventure"),
    ("biography", "biography"),
    ("history", "history"),
    ("historical", "history"),
    ("musical", "music"),
    ("music", "music"),
    ("sports", "sport"),
    ("sport", "sport"),
    ("western", "western"),
    ("reality", "reality"),
    ("children", "children"),
    ("kids", "kids"),
    ("war", "war"),
    ("independent", "independent"),
    ("suspense", "suspense"),
    ("melodrama", "melodrama"),
    ("medical", "medical"),
    ("supernatural", "supernatural"),
    ("psychological", "psychological"),
]


def _explode(series: pd.Series) -> pd.Series:
    cleaned = series.dropna().astype(str).str.split(",").explode().str.strip()
    return cleaned[(cleaned != "") & (cleaned.str.lower() != "nan")]


def _dedupe_kdramas(df: pd.DataFrame, title_col: str | None) -> pd.DataFrame:
    if df.empty or not title_col or title_col not in df.columns or "_source_file" not in df.columns:
        return df
    work = df.copy()
    work["_is_mdl"] = work["_source_file"].astype(str).str.lower().str.contains("mdl").astype(int)
    work["_nt"] = work[title_col].astype(str).str.strip().str.lower()
    return (
        work.sort_values("_is_mdl", ascending=False)
        .drop_duplicates(subset=["_nt"], keep="first")
        .drop(columns=["_is_mdl", "_nt"], errors="ignore")
    )


def _extract_year_filter(q_low: str) -> tuple[int | None, int | None, str | None]:
    m = re.search(r"\b(?:between\s+)?(19\d{2}|20\d{2})\s*(?:and|to|[-–])\s*(19\d{2}|20\d{2})\b", q_low)
    if m:
        y1, y2 = int(m.group(1)), int(m.group(2))
        lo, hi = min(y1, y2), max(y1, y2)
        return lo, hi, f"{lo}–{hi}"
    m = re.search(r"\b(?:after|since|from)\s+(19\d{2}|20\d{2})\b", q_low)
    if m:
        y = int(m.group(1))
        return y, None, f"≥ {y}"
    m = re.search(r"\b(?:before|until|prior to)\s+(19\d{2}|20\d{2})\b", q_low)
    if m:
        y = int(m.group(1))
        return None, y, f"≤ {y}"
    m = re.search(r"\b(?:in|year|released)\s+(19\d{2}|20\d{2})\b", q_low)
    if m:
        y = int(m.group(1))
        return y, y, str(y)
    m = re.search(r"\b(19\d{2}|20\d{2})\b", q_low)
    if m and not any(w in q_low for w in ("top ", "best ", "limit ")):
        y = int(m.group(1))
        return y, y, str(y)
    return None, None, None


def _extract_top_n(q_low: str, default: int = 10) -> int:
    m = re.search(r"\btop\s+(\d{1,2})\b", q_low)
    if m:
        return max(1, min(int(m.group(1)), 25))
    return default


def _extract_platform(q_low: str, df: pd.DataFrame, plat_col: str | None) -> str | None:
    if not plat_col or plat_col not in df.columns:
        return None
    available = set(df[plat_col].dropna().astype(str).unique().tolist())
    for alias in sorted(PLATFORM_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", q_low) or alias in q_low:
            target = PLATFORM_ALIASES[alias]
            if target in available:
                return target
    for p in sorted(available, key=len, reverse=True):
        if p.lower() in q_low:
            return p
    return None


def _extract_genre(q_low: str, df: pd.DataFrame, genre_col: str | None) -> str | None:
    # Remove K-Drama / Korean Drama phrases so "drama" isn't treated as a separate genre filter
    cleaned_q = re.sub(r"\b(k-dramas?|k dramas?|korean dramas?|kdramas?)\b", "", q_low)
    for alias, canonical in GENRE_ALIASES:
        if re.search(rf"\b{re.escape(alias)}\b", cleaned_q):
            return canonical
    if genre_col and genre_col in df.columns:
        for tok in sorted(_explode(df[genre_col]).str.lower().unique().tolist(), key=len, reverse=True):
            if len(tok) >= 4 and re.search(rf"\b{re.escape(tok)}\b", cleaned_q):
                return tok
    return None


def _extract_country(q_low: str, df: pd.DataFrame, country_col: str | None) -> str | None:
    if not country_col or country_col not in df.columns:
        return None
    # Remove "korean drama" so it maps to K-Drama platform rather than filtering country on Netflix unless explicitly asked
    cleaned_q = re.sub(r"\b(korean dramas?)\b", "", q_low)
    for alias in sorted(COUNTRY_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", cleaned_q):
            return COUNTRY_ALIASES[alias]
    for c in sorted(_explode(df[country_col]).unique().tolist(), key=len, reverse=True):
        if len(c) >= 4 and re.search(rf"\b{re.escape(c.lower())}\b", cleaned_q):
            return c
    return None


def _extract_type(q_low: str) -> str | None:
    has_movie = bool(re.search(r"\b(movies?|films?)\b", q_low))
    has_tv = bool(re.search(r"\b(tv\s*shows?|tv\s*series|series|shows?)\b", q_low))
    if has_movie and not has_tv:
        return "Movie"
    if has_tv and not has_movie:
        return "TV Show"
    return None


def _parse_minutes(series: pd.Series) -> pd.Series:
    def _conv(val: object) -> float | None:
        if pd.isna(val):
            return None
        txt = str(val).lower()
        if "season" in txt:
            return None
        hr = re.search(r"(\d+)\s*hr", txt)
        mn = re.search(r"(\d+)\s*min", txt)
        if not hr and not mn:
            return None
        total = (int(hr.group(1)) * 60 if hr else 0) + (int(mn.group(1)) if mn else 0)
        return float(total) if total > 0 else None

    return series.map(_conv).dropna()


def _parse_seasons(series: pd.Series) -> pd.Series:
    extracted = series.dropna().astype(str).str.extract(r"(\d+)\s*season", flags=re.IGNORECASE)[0]
    return pd.to_numeric(extracted, errors="coerce").dropna().astype(int)


def _apply_filters(
    df: pd.DataFrame,
    cols: dict[str, str | None],
    plat_filter: str | None,
    type_filter: str | None,
    genre_kw: str | None,
    country_kw: str | None,
    yr_lo: int | None,
    yr_hi: int | None,
) -> tuple[pd.DataFrame, list[str]]:
    work = df.copy()
    tags: list[str] = []
    plat_col, type_col, genre_col, country_col, year_col = (
        cols.get("platform"),
        cols.get("type"),
        cols.get("genre"),
        cols.get("country"),
        cols.get("year"),
    )

    if plat_filter and plat_col:
        work = work[work[plat_col].astype(str) == plat_filter]
        if plat_filter == "K-Drama":
            work = _dedupe_kdramas(work, cols.get("title"))
        tags.append(plat_filter)
    if type_filter and type_col:
        work = work[work[type_col].astype(str) == type_filter]
        tags.append(type_filter)
    if genre_kw and genre_col:
        work = work[work[genre_col].fillna("").astype(str).str.contains(genre_kw, case=False, regex=False)]
        tags.append(f"Genre: {genre_kw.title()}")
    if country_kw and country_col:
        pat = rf"(?:^|,\s*){re.escape(country_kw)}(?:\s*,|$)"
        work = work[work[country_col].fillna("").astype(str).str.contains(pat, case=False, regex=True)]
        tags.append(f"Country: {country_kw}")
    if (yr_lo is not None or yr_hi is not None) and year_col:
        yr_num = pd.to_numeric(work[year_col], errors="coerce")
        if yr_lo is not None and yr_hi is not None:
            work = work[(yr_num >= yr_lo) & (yr_num <= yr_hi)]
            tags.append(f"Year: {yr_lo}" if yr_lo == yr_hi else f"Years: {yr_lo}–{yr_hi}")
        elif yr_lo is not None:
            work = work[yr_num >= yr_lo]
            tags.append(f"Year ≥ {yr_lo}")
        elif yr_hi is not None:
            work = work[yr_num <= yr_hi]
            tags.append(f"Year ≤ {yr_hi}")
    return work, tags


def _scope_note(tags: list[str], count: int) -> str:
    label = " · ".join(tags) if tags else "All loaded platforms"
    return f"Scope: **{label}** ({count:,} matching real records)"


def answer_question(
    question: str,
    df: pd.DataFrame,
    cols: dict[str, str | None],
    platform_color_fn: Callable[[str, int], tuple[str, str]],
    apply_chart_layout: Callable[..., go.Figure],
) -> dict[str, object]:
    """Accurate, deterministic, zero-hallucination analyst over real loaded CSVs."""
    q = question.strip()
    q_low = q.lower()

    plat_col = cols.get("platform")
    type_col = cols.get("type")
    genre_col = cols.get("genre")
    country_col = cols.get("country")
    year_col = cols.get("year")
    rating_col = cols.get("rating")
    score_col = cols.get("score")
    title_col = cols.get("title")
    dir_col = cols.get("director")
    cast_col = cols.get("cast")
    dur_col = cols.get("duration")
    desc_col = "description" if "description" in df.columns else None

    if df.empty:
        return {
            "question": q,
            "headline": "No dataset loaded",
            "answer": "Please upload a real CSV dataset in the sidebar first.",
            "insights": [],
            "fig": None,
            "table": None,
        }

    top_n = _extract_top_n(q_low, default=10)
    plat_filter = _extract_platform(q_low, df, plat_col)
    type_filter = _extract_type(q_low)
    genre_kw = _extract_genre(q_low, df, genre_col)
    country_kw = _extract_country(q_low, df, country_col)
    yr_lo, yr_hi, _ = _extract_year_filter(q_low)

    # 1. Growing / Trending Genres
    if genre_col and year_col and any(w in q_low for w in ("grow", "growing", "trending", "rising", "increase", "increasing", "emerging", "momentum")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, None, country_kw, None, None)
        work["_y"] = pd.to_numeric(work[year_col], errors="coerce")
        work = work.dropna(subset=["_y", genre_col])
        work["_y"] = work["_y"].astype(int)
        if not work.empty:
            max_y = int(work["_y"].max())
            r_start, p_end = max_y - 4, max_y - 5
            p_start = p_end - 4
            recent = _explode(work[(work["_y"] >= r_start) & (work["_y"] <= max_y)][genre_col]).value_counts()
            prev = _explode(work[(work["_y"] >= p_start) & (work["_y"] <= p_end)][genre_col]).value_counts()
            rows = []
            for g in set(recent.index) | set(prev.index):
                rc, pc = int(recent.get(g, 0)), int(prev.get(g, 0))
                if rc >= 20 and rc > pc:
                    pct = ((rc - pc) / pc * 100.0) if pc > 0 else None
                    rows.append({
                        "Genre": g,
                        f"{p_start}–{p_end}": pc,
                        f"{r_start}–{max_y}": rc,
                        "Net Growth": rc - pc,
                        "Growth (%)": round(pct, 1) if pct is not None else None,
                    })
            if rows:
                gdf = pd.DataFrame(rows).sort_values("Net Growth", ascending=False).head(top_n)
                top = gdf.iloc[0]
                pct_s = f" (+{top['Growth (%)']:.1f}%)" if pd.notna(top["Growth (%)"]) else ""
                fig = px.bar(
                    gdf, x="Net Growth", y="Genre", orientation="h",
                    color="Net Growth", color_continuous_scale=["#6D28D9", "#B44CFF", "#E50914"],
                )
                fig = apply_chart_layout(fig, title=f"Fastest-Growing Genres ({r_start}–{max_y} vs {p_start}–{p_end})", height=400, show_legend=False)
                fig.update_layout(coloraxis_showscale=False)
                fig.update_yaxes(autorange="reversed")
                insights = [
                    _scope_note(tags, len(work)),
                    f"Top 3 by net title growth: **{', '.join(gdf['Genre'].head(3).tolist())}**.",
                ]
                fp = gdf.dropna(subset=["Growth (%)"]).sort_values("Growth (%)", ascending=False)
                if not fp.empty:
                    f0 = fp.iloc[0]
                    insights.append(f"Fastest % jump: **{f0['Genre']}** (+{f0['Growth (%)']:.1f}%).")
                return {
                    "question": q,
                    "headline": f"Top growing genre: {top['Genre']}",
                    "answer": f"Comparing **{r_start}–{max_y}** vs **{p_start}–{p_end}**, **{top['Genre']}** added the most volume with **+{int(top['Net Growth']):,} titles**{pct_s}.",
                    "insights": insights,
                    "fig": fig,
                    "table": gdf,
                }

    # 2. K-Drama Watch Platforms / Original Networks
    if plat_filter == "K-Drama" and any(w in q_low for w in ("watch", "where", "network", "channel", "broadcast")):
        work, tags = _apply_filters(df, cols, "K-Drama", None, genre_kw, None, yr_lo, yr_hi)
        col_use = "watch_platforms" if any(w in q_low for w in ("watch", "where")) and "watch_platforms" in work.columns else ("original_network" if "original_network" in work.columns else None)
        if col_use and not work.empty:
            counts = _explode(work[col_use]).value_counts().head(top_n).reset_index(name="K-Dramas")
            label = "Streaming Platforms" if col_use == "watch_platforms" else "Original Networks"
            counts = counts.rename(columns={counts.columns[0]: label[:-1]})
            top = counts.iloc[0]
            fig = px.bar(counts, x="K-Dramas", y=counts.columns[0], orientation="h", color_discrete_sequence=["#FF6B8B"])
            fig = apply_chart_layout(fig, title=f"K-Dramas by {label}", height=380, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            return {
                "question": q,
                "headline": f"Top K-Drama {label[:-1].lower()}: {top.iloc[0]} ({int(top['K-Dramas']):,})",
                "answer": f"**{top.iloc[0]}** leads with **{int(top['K-Dramas']):,} unique K-Dramas** (deduplicated across loaded K-Drama CSVs).",
                "insights": [_scope_note(tags, len(work)), f"Missing `{col_use}` rows: **{int(work[col_use].isna().sum()):,}**."],
                "fig": fig,
                "table": counts,
            }

    # 3. Duration / Runtime / Seasons / Episodes
    if dur_col and any(w in q_low for w in ("duration", "runtime", "longest", "shortest", "how long", "season", "seasons", "episode", "episodes")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        if any(w in q_low for w in ("season", "seasons")):
            seasons = _parse_seasons(work[dur_col])
            if not seasons.empty:
                sc = seasons.value_counts().sort_index().reset_index(name="TV Shows")
                sc = sc.rename(columns={sc.columns[0]: "Seasons"})
                mode_s = int(seasons.value_counts().index[0])
                fig = px.bar(sc, x="Seasons", y="TV Shows", color_discrete_sequence=["#B44CFF"])
                fig = apply_chart_layout(fig, title="TV Show Season Distribution", height=360, show_legend=False)
                return {
                    "question": q,
                    "headline": f"Most common: {mode_s} season{'s' if mode_s != 1 else ''}",
                    "answer": f"Across **{len(seasons):,} TV shows** with season data, the most common count is **{mode_s} season{'s' if mode_s != 1 else ''}** ({int(seasons.value_counts().iloc[0]):,} shows; max: **{int(seasons.max())}**).",
                    "insights": [_scope_note(tags, len(work))],
                    "fig": fig,
                    "table": sc.head(12),
                }
        if any(w in q_low for w in ("episode", "episodes")) and "episodes" in work.columns:
            eps = pd.to_numeric(work["episodes"], errors="coerce").dropna()
            if not eps.empty:
                ec = eps.astype(int).value_counts().head(12).sort_index().reset_index(name="Shows")
                ec = ec.rename(columns={ec.columns[0]: "Episodes"})
                fig = px.bar(ec, x="Episodes", y="Shows", color_discrete_sequence=["#FF6B8B"])
                fig = apply_chart_layout(fig, title="Episode Count Distribution", height=360, show_legend=False)
                return {
                    "question": q,
                    "headline": f"Average: {eps.mean():.1f} episodes (median {eps.median():.0f})",
                    "answer": f"Across **{len(eps):,} series** with episode counts, the average is **{eps.mean():.1f} episodes** and the median is **{eps.median():.0f}**.",
                    "insights": [_scope_note(tags, len(work))],
                    "fig": fig,
                    "table": ec,
                }
        mins = _parse_minutes(work[dur_col])
        if not mins.empty:
            fig = px.histogram(mins, nbins=28, labels={"value": "Minutes", "count": "Titles"}, color_discrete_sequence=["#1CE783"])
            fig = apply_chart_layout(fig, title=f"Duration Distribution (avg {mins.mean():.1f} min · median {mins.median():.0f} min)", height=360, show_legend=False)
            tmp = work.loc[mins.index, [c for c in (title_col, plat_col, year_col, dur_col) if c and c in work.columns]].copy()
            tmp["_min"] = mins
            if "shortest" in q_low:
                tbl = tmp.sort_values("_min", ascending=True).drop(columns=["_min"]).head(top_n)
                head = f"Shortest duration: {int(mins.min())} min"
            elif "longest" in q_low:
                tbl = tmp.sort_values("_min", ascending=False).drop(columns=["_min"]).head(top_n)
                head = f"Longest duration: {int(mins.max())} min"
            else:
                tbl = tmp.sort_values("_min", ascending=False).drop(columns=["_min"]).head(top_n)
                head = f"Average duration: {mins.mean():.1f} min"
            return {
                "question": q,
                "headline": head,
                "answer": f"Across **{len(mins):,} titles** with minute-based durations, the average is **{mins.mean():.1f} min** and median is **{mins.median():.0f} min** (range: {int(mins.min())}–{int(mins.max())} min).",
                "insights": [_scope_note(tags, len(work)), "Series listed in seasons are excluded from minute averages."],
                "fig": fig,
                "table": tbl,
            }

    # 4. Directors & Cast / Actors
    if (dir_col or cast_col) and any(w in q_low for w in ("director", "directors", "directed by", "actor", "actors", "cast", "star", "starring", "performer")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        want_dir = any(w in q_low for w in ("director", "directors", "directed by"))
        target_col = dir_col if want_dir and dir_col else cast_col
        label = "Directors" if want_dir else "Cast Members"

        # Check specific person query ("directed by X" / "starring X")
        m_person = re.search(r"(?:directed by|starring|featuring|movies by|shows by)\s+([a-zA-Z .'-]+)", q, flags=re.IGNORECASE)
        if m_person and target_col:
            person = m_person.group(1).strip(" ?.!")
            hits = work[work[target_col].fillna("").astype(str).str.contains(person, case=False, regex=False)]
            if not hits.empty:
                show_cols = [c for c in (title_col, plat_col, type_col, year_col, score_col) if c and c in hits.columns]
                fig = None
                if plat_col:
                    pc = hits[plat_col].value_counts().reset_index(name="Titles")
                    pc = pc.rename(columns={pc.columns[0]: "Platform"})
                    fig = px.bar(pc, x="Platform", y="Titles", color_discrete_sequence=["#E50914"])
                    fig = apply_chart_layout(fig, title=f"{person} — Titles by Platform", height=320, show_legend=False)
                return {
                    "question": q,
                    "headline": f"Found {len(hits):,} titles for {person}",
                    "answer": f"Found **{len(hits):,} listed titles** matching **{person}** in `{target_col}`.",
                    "insights": [_scope_note(tags, len(hits))],
                    "fig": fig,
                    "table": hits[show_cols].head(top_n),
                }

        if target_col:
            counts = _explode(work[target_col]).value_counts().head(top_n).reset_index(name="Titles")
            counts = counts.rename(columns={counts.columns[0]: label[:-1]})
            if not counts.empty:
                top = counts.iloc[0]
                fig = px.bar(counts, x="Titles", y=counts.columns[0], orientation="h", color_discrete_sequence=["#E50914" if want_dir else "#B44CFF"])
                fig = apply_chart_layout(fig, title=f"Top {top_n} {label} (Excluding Missing)", height=390, show_legend=False)
                fig.update_yaxes(autorange="reversed")
                return {
                    "question": q,
                    "headline": f"Top {label[:-1].lower()}: {top.iloc[0]} ({int(top['Titles']):,} titles)",
                    "answer": f"**{top.iloc[0]}** has the most listed appearances (**{int(top['Titles']):,}**) among rows with `{target_col}` data.",
                    "insights": [_scope_note(tags, len(work)), f"Excluded **{int(work[target_col].isna().sum()):,}** rows with missing `{target_col}`."],
                    "fig": fig,
                    "table": counts,
                }

    # 5. Movies vs TV Shows comparison
    if type_col and plat_col and any(w in q_low for w in ("vs", "versus", "compare", "split", "mix")) and ("movie" in q_low or "tv" in q_low or "format" in q_low):
        work, tags = _apply_filters(df, cols, plat_filter, None, genre_kw, country_kw, yr_lo, yr_hi)
        work = work[work[type_col].astype(str) != "Unknown"]
        if not work.empty:
            comp = work.groupby([plat_col, type_col]).size().reset_index(name="Titles")
            fig = px.bar(comp, x=plat_col, y="Titles", color=type_col, barmode="group", color_discrete_sequence=["#E50914", "#B44CFF"])
            fig = apply_chart_layout(fig, title="Movies vs TV Shows by Platform", height=380, show_legend=True)
            t_tot = work[type_col].value_counts()
            return {
                "question": q,
                "headline": f"{t_tot.index[0]} dominates ({int(t_tot.iloc[0]) / len(work) * 100:.1f}%)",
                "answer": f"Across **{len(work):,}** titles with known format metadata, **{t_tot.index[0]}** accounts for **{int(t_tot.iloc[0]):,} ({int(t_tot.iloc[0]) / len(work) * 100:.1f}%)**.",
                "insights": [_scope_note(tags, len(work)), "Records with `Unknown` type (e.g., IMDb) are excluded from the strict format split."],
                "fig": fig,
                "table": comp,
            }

    # 6. Scores / Highest-rated / Average score
    if score_col and any(w in q_low for w in ("score", "highest rated", "top rated", "best ", "average rating", "highest rating", "rated")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        work = work[work[score_col].notna()]
        if not work.empty:
            if plat_col and not plat_filter and any(w in q_low for w in ("platform", "average", "compare", "which has")):
                grp = (
                    work.groupby(plat_col)[score_col]
                    .agg(["mean", "count", "max"])
                    .reset_index()
                    .rename(columns={plat_col: "Platform", "mean": "Avg Score", "count": "Rated Titles", "max": "Max Score"})
                    .sort_values("Avg Score", ascending=False)
                )
                grp["Avg Score"] = grp["Avg Score"].round(2)
                top = grp.iloc[0]
                fig = px.bar(grp, x="Platform", y="Avg Score", color="Platform", color_discrete_map={str(p): platform_color_fn(str(p), i)[0] for i, p in enumerate(grp["Platform"])})
                fig = apply_chart_layout(fig, title="Average User Score by Platform (0–10)", height=360, show_legend=False)
                fig.update_yaxes(range=[0, 10])
                return {
                    "question": q,
                    "headline": f"Highest avg score: {top['Platform']} ({top['Avg Score']:.2f}/10)",
                    "answer": f"Among datasets with numeric user ratings, **{top['Platform']}** averages **{top['Avg Score']:.2f} / 10** across **{int(top['Rated Titles']):,} rated titles**.",
                    "insights": [_scope_note(tags, len(work)), "Only sources containing numeric user scores (IMDb, K-Drama) are included."],
                    "fig": fig,
                    "table": grp,
                }
            show_cols = [c for c in (title_col, plat_col, year_col, score_col, "votes") if c and c in work.columns]
            tbl = work[show_cols].sort_values(score_col, ascending=False).head(top_n)
            fig = px.histogram(work[score_col], nbins=20, labels={"value": "Score (0–10)", "count": "Titles"}, color_discrete_sequence=["#F5C518"])
            fig = apply_chart_layout(fig, title=f"Score Distribution (avg {work[score_col].mean():.2f} / 10)", height=340, show_legend=False)
            best_t = str(tbl.iloc[0][title_col]) if title_col else "Top title"
            best_s = float(tbl.iloc[0][score_col])
            return {
                "question": q,
                "headline": f"Top rated: {best_t} ({best_s:.1f}/10)",
                "answer": f"Across **{len(work):,}** matching rated titles, the average score is **{work[score_col].mean():.2f} / 10** and the highest-rated is **{best_t}** (**{best_s:.1f} / 10**).",
                "insights": [_scope_note(tags, len(work)), f"Range: **{work[score_col].min():.1f}** to **{work[score_col].max():.1f}**."],
                "fig": fig,
                "table": tbl,
            }

    # 7. Countries producing the most content
    if country_col and any(w in q_low for w in ("country", "countries", "nation", "region", "produces", "produce", "origin")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, None, yr_lo, yr_hi)
        cc = _explode(work[country_col]).value_counts().head(top_n).reset_index(name="Titles")
        cc = cc.rename(columns={cc.columns[0]: "Country"})
        if not cc.empty:
            top = cc.iloc[0]
            tagged = int(work[country_col].notna().sum())
            missing = len(work) - tagged
            share = (int(top["Titles"]) / tagged * 100.0) if tagged else 0.0
            fig = px.bar(cc, x="Titles", y="Country", orientation="h", color_discrete_sequence=["#E50914"])
            fig = apply_chart_layout(fig, title=f"Top {top_n} Content-Producing Countries", height=400, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            insights = [_scope_note(tags, len(work))]
            if len(cc) > 1:
                insights.append(f"Runner-up: **{cc.iloc[1]['Country']}** ({int(cc.iloc[1]['Titles']):,} titles).")
            if missing > 0:
                insights.append(f"**{missing:,}** rows do not specify a country (not estimated).")
            return {
                "question": q,
                "headline": f"Top country: {top['Country']} ({int(top['Titles']):,} titles)",
                "answer": f"**{top['Country']}** leads with **{int(top['Titles']):,} tagged titles** ({share:.1f}% of {tagged:,} rows with country metadata).",
                "insights": insights,
                "fig": fig,
                "table": cc,
            }

    # 8. Top / Most common genres
    if genre_col and any(w in q_low for w in ("top genre", "top genres", "common genre", "common genres", "popular genre", "most genre", "genres on", "genres in")) and not plat_filter == "all":
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, None, country_kw, yr_lo, yr_hi)
        gc = _explode(work[genre_col]).value_counts().head(top_n).reset_index(name="Titles")
        gc = gc.rename(columns={gc.columns[0]: "Genre"})
        if not gc.empty:
            top = gc.iloc[0]
            fig = px.bar(gc, x="Titles", y="Genre", orientation="h", color_discrete_sequence=["#B44CFF"])
            fig = apply_chart_layout(fig, title=f"Top {top_n} Genres", height=390, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            return {
                "question": q,
                "headline": f"Most common genre: {top['Genre']} ({int(top['Titles']):,})",
                "answer": f"**{top['Genre']}** is the most frequently listed genre with **{int(top['Titles']):,} occurrences** (multi-genre titles count toward each listed genre).",
                "insights": [_scope_note(tags, len(work))],
                "fig": fig,
                "table": gc,
            }

    # 9. Platform ranking for a slice (e.g., "Which platform has the most thriller movies?")
    if plat_col and any(w in q_low for w in ("which platform", "platform has", "streaming platform", "most thriller", "most horror", "most comedy", "most action", "most drama", "most documentary")):
        work, tags = _apply_filters(df, cols, None, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        pc = work[plat_col].fillna("Unknown").astype(str).value_counts().reset_index(name="Titles")
        pc = pc.rename(columns={pc.columns[0]: "Platform"})
        if not pc.empty:
            tot = int(pc["Titles"].sum())
            top = pc.iloc[0]
            share = (int(top["Titles"]) / tot * 100.0) if tot else 0.0
            slice_label = " · ".join(tags) if tags else "titles"
            fig = px.bar(pc, x="Platform", y="Titles", color="Platform", color_discrete_map={str(p): platform_color_fn(str(p), i)[0] for i, p in enumerate(pc["Platform"])})
            fig = apply_chart_layout(fig, title=f"Matching Titles by Platform ({slice_label})", height=380, show_legend=False)
            insights = [_scope_note(tags, tot)]
            if len(pc) > 1:
                insights.append(f"Ahead of **{pc.iloc[1]['Platform']}** ({int(pc.iloc[1]['Titles']):,}) by **{int(top['Titles']) - int(pc.iloc[1]['Titles']):,} titles**.")
            if type_filter == "Movie":
                insights.append("Sources without a `type` column (such as IMDb) are excluded from strict Movie-only counts.")
            return {
                "question": q,
                "headline": f"{top['Platform']} leads with {int(top['Titles']):,} matching titles",
                "answer": f"**{top['Platform']}** has the most matching records ({slice_label}) with **{int(top['Titles']):,}** out of **{tot:,}** titles (**{share:.1f}%** share).",
                "insights": insights,
                "fig": fig,
                "table": pc,
            }

    # 10. Exact "How many ..." count query
    if q_low.startswith("how many") or "count of" in q_low or "number of" in q_low:
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        denom = len(df[df[plat_col].astype(str) == plat_filter]) if (plat_filter and plat_col) else len(df)
        if plat_filter == "K-Drama":
            denom = len(_dedupe_kdramas(df[df[plat_col].astype(str) == "K-Drama"], title_col))
        share = (len(work) / denom * 100.0) if denom else 0.0
        fig = None
        tbl = None
        if plat_col and not plat_filter:
            pc = work[plat_col].value_counts().reset_index(name="Titles")
            pc = pc.rename(columns={pc.columns[0]: "Platform"})
            fig = px.bar(pc, x="Platform", y="Titles", color="Platform", color_discrete_map={str(p): platform_color_fn(str(p), i)[0] for i, p in enumerate(pc["Platform"])})
            fig = apply_chart_layout(fig, title="Matching Count by Platform", height=340, show_legend=False)
            tbl = pc
        elif year_col and not work.empty:
            yc = pd.to_numeric(work[year_col], errors="coerce").dropna().astype(int).value_counts().sort_index().reset_index(name="Titles")
            yc = yc.rename(columns={yc.columns[0]: "Year"})
            if not yc.empty:
                fig = px.area(yc, x="Year", y="Titles")
                fig = apply_chart_layout(fig, title="Matching Titles by Release Year", height=340, show_legend=False)
                tbl = yc.sort_values("Titles", ascending=False).head(10)
        return {
            "question": q,
            "headline": f"{len(work):,} matching titles",
            "answer": f"There are **{len(work):,} real titles** matching your criteria (**{share:.1f}%** of the {denom:,} titles in scope).",
            "insights": [_scope_note(tags, len(work))],
            "fig": fig,
            "table": tbl,
        }

    # 11. Peak release year / timeline
    if year_col and any(w in q_low for w in ("year", "peak", "when", "timeline", "history", "over time", "oldest", "newest", "release")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        years = pd.to_numeric(work[year_col], errors="coerce").dropna().astype(int)
        if not years.empty:
            yc = years.value_counts().sort_index().reset_index(name="Titles")
            yc = yc.rename(columns={yc.columns[0]: "Year"})
            peak = yc.loc[yc["Titles"].idxmax()]
            fig = px.area(yc, x="Year", y="Titles")
            fig = apply_chart_layout(fig, title="Titles by Release Year", height=360, show_legend=False)
            fig.update_traces(line={"color": "#E50914", "width": 2.5}, fill="tozeroy", fillgradient={"type": "vertical", "colorscale": [[0.0, "rgba(229,9,20,0.02)"], [1.0, "rgba(229,9,20,0.30)"]]})
            return {
                "question": q,
                "headline": f"Peak release year: {int(peak['Year'])} ({int(peak['Titles']):,} titles)",
                "answer": f"Matching titles span **{int(years.min())}**–**{int(years.max())}** with a peak in **{int(peak['Year'])}** (**{int(peak['Titles']):,} titles**).",
                "insights": [_scope_note(tags, len(work)), f"Average release year: **{years.mean():.0f}**; median: **{years.median():.0f}**."],
                "fig": fig,
                "table": yc.sort_values("Titles", ascending=False).head(10),
            }

    # 12. Maturity ratings
    if rating_col and any(w in q_low for w in ("maturity", "certificate", "age", "tv-ma", "pg-13", "r rated", "tv-14")):
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, genre_kw, country_kw, yr_lo, yr_hi)
        rc = work[rating_col].dropna().astype(str).value_counts().head(top_n).reset_index(name="Titles")
        rc = rc.rename(columns={rc.columns[0]: "Maturity Rating"})
        if not rc.empty:
            top = rc.iloc[0]
            fig = px.bar(rc, x="Maturity Rating", y="Titles", color_discrete_sequence=["#2F80ED"])
            fig = apply_chart_layout(fig, title="Top Maturity Ratings", height=360, show_legend=False)
            return {
                "question": q,
                "headline": f"Most common rating: {top['Maturity Rating']} ({int(top['Titles']):,})",
                "answer": f"**{top['Maturity Rating']}** is the most common maturity rating with **{int(top['Titles']):,} titles**.",
                "insights": [_scope_note(tags, len(work))],
                "fig": fig,
                "table": rc,
            }

    # 13. Keyword search fallback
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "have", "has", "are", "was", "were",
        "what", "which", "who", "how", "many", "most", "show", "tell", "about", "list", "find",
        "give", "top", "best", "all", "into", "more", "than", "does", "platform", "content", "titles",
    }
    terms = [t for t in re.findall(r"[a-zA-Z0-9]+", q_low) if len(t) >= 3 and t not in stopwords]
    search_cols = [c for c in (title_col, dir_col, cast_col, genre_col, desc_col) if c and c in df.columns]
    if terms and search_cols:
        work, tags = _apply_filters(df, cols, plat_filter, type_filter, None, country_kw, yr_lo, yr_hi)
        mask = pd.Series(False, index=work.index)
        for col in search_cols:
            col_s = work[col].fillna("").astype(str)
            for t in terms[:3]:
                mask = mask | col_s.str.contains(t, case=False, regex=False)
        hits = work[mask]
        if not hits.empty:
            show_cols = [c for c in (title_col, plat_col, type_col, year_col, score_col) if c and c in hits.columns]
            fig = None
            if plat_col:
                ph = hits[plat_col].value_counts().reset_index(name="Matches")
                ph = ph.rename(columns={ph.columns[0]: "Platform"})
                fig = px.bar(ph, x="Platform", y="Matches", color_discrete_sequence=["#B44CFF"])
                fig = apply_chart_layout(fig, title=f"Matches for '{', '.join(terms[:3])}'", height=320, show_legend=False)
            return {
                "question": q,
                "headline": f"Found {len(hits):,} matching titles",
                "answer": f"Found **{len(hits):,} real titles** matching: **{', '.join(terms[:3])}**.",
                "insights": [_scope_note(tags, len(hits))],
                "fig": fig,
                "table": hits[show_cols].head(15) if show_cols else None,
            }

    return {
        "question": q,
        "headline": "I couldn't map that question yet",
        "answer": (
            "Ask StreamScope computes exact answers directly from your real CSV datasets without guessing. "
            "Try asking about platforms, genres, countries, release years, counts ('How many Indian movies are on Netflix?'), "
            "durations, directors, cast, or top-rated K-Dramas."
        ),
        "insights": [_scope_note([], len(df))],
        "fig": None,
        "table": None,
    }

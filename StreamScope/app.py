from __future__ import annotations

import base64
import html
import re
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

from modules.ask_analyst import answer_question
from modules.netflix_dashboard import render_netflix_dashboard


if get_script_run_ctx(suppress_warning=True) is None:
    raise SystemExit(
        "StreamScope must be run with Streamlit:\n"
        "  streamlit run app.py"
    )


st.set_page_config(
    page_title="StreamScope",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)


PLATFORM_COLORS: dict[str, tuple[str, str]] = {
    "netflix": ("#E50914", "Originals, films and global series."),
    "amazon prime": ("#00A8E1", "Originals, cinema and broad entertainment."),
    "prime video": ("#00A8E1", "Originals, cinema and broad entertainment."),
    "disney": ("#2F80ED", "Franchises, family and regional stories."),
    "hotstar": ("#2F80ED", "Franchises, family and regional stories."),
    "hulu": ("#1CE783", "Current television, originals and film."),
    "max": ("#7B61FF", "Prestige series and feature films."),
    "hbo": ("#7B61FF", "Prestige series and feature films."),
    "apple tv": ("#A1A8B8", "Curated original series and films."),
    "peacock": ("#F5A623", "Television, film and live specials."),
    "paramount": ("#0064FF", "Studio films and series catalogs."),
    "imdb": ("#F5C518", "Top-rated titles with user scores and votes."),
    "k-drama": ("#FF6B8B", "Curated Korean drama series and ratings."),
}

FALLBACK_PALETTE = [
    "#E50914",
    "#B44CFF",
    "#00A8E1",
    "#1CE783",
    "#2F80ED",
    "#F5A623",
    "#FF6B8B",
]


def render_html(markup: str) -> None:
    """Render HTML safely without Markdown treating indented lines as code blocks."""
    cleaned = "\n".join(line.strip() for line in markup.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


def normalize_content_type(series: pd.Series) -> pd.Series:
    """Normalize explicit content-type labels; preserve missing values as 'Unknown'."""
    def _classify(value: object) -> str:
        if pd.isna(value):
            return "Unknown"
        text = str(value).strip().lower()
        if not text or text in ("nan", "none", "n/a", "unknown"):
            return "Unknown"
        if re.search(r"\b(movies?|films?)\b", text):
            return "Movie"
        if re.search(r"\b(tv\s*shows?|tv\s*series|tv|series|shows?|mini-?series|docuseries)\b", text):
            return "TV Show"
        return "Unknown"

    return series.map(_classify)


def load_css() -> None:
    css_path = Path(__file__).resolve().parent / "assets" / "style.css"
    if css_path.is_file():
        st.markdown(
            f"<style>{css_path.read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True,
        )


def init_state() -> None:
    defaults = {
        "compact_metrics": False,
        "show_release_insights": True,
        "show_chart_grid": True,
        "top_n_categories": 12,
        "analyst_history": [],
        "pending_question": None,
        "selected_platform": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def infer_platform_from_filename(filename: str) -> str | None:
    stem = Path(filename).stem.lower().replace("_", " ").replace("-", " ")
    if "netflix" in stem:
        return "Netflix"
    if "amazon" in stem or "prime" in stem:
        return "Amazon Prime Video"
    if "disney" in stem and "hotstar" in stem:
        return "Disney+ Hotstar"
    if "disney" in stem:
        return "Disney+"
    if "hotstar" in stem:
        return "Hotstar"
    if "hulu" in stem:
        return "Hulu"
    if "apple" in stem:
        return "Apple TV+"
    if "hbo" in stem or re.search(r"\bmax\b", stem):
        return "Max"
    if "peacock" in stem:
        return "Peacock"
    if "paramount" in stem:
        return "Paramount+"
    if "imdb" in stem:
        return "IMDb"
    if "kdrama" in stem or "k drama" in stem:
        return "K-Drama"
    return None


def platform_meta(name: str, index: int = 0) -> tuple[str, str]:
    low = name.lower()
    for key, meta in PLATFORM_COLORS.items():
        if key in low:
            return meta
    return FALLBACK_PALETTE[index % len(FALLBACK_PALETTE)], "Loaded catalog dataset."


def get_platform_category(name: str) -> str:
    low = name.lower()
    if "imdb" in low:
        return "Ratings / Data Source"
    if "k-drama" in low or "kdrama" in low:
        return "Curated Catalog"
    return "Streaming Platform"


def get_platform_logo_uri(name: str, accent_color: str = "#E50914") -> str:
    logos_dir = Path(__file__).resolve().parent / "assets" / "logos"
    low = name.lower()
    logo_map = {
        "netflix": "netflix.svg",
        "amazon": "amazon_prime.svg",
        "prime": "amazon_prime.svg",
        "disney": "disney_plus.svg",
        "hotstar": "disney_plus.svg",
        "imdb": "imdb.svg",
        "k-drama": "kdrama.svg",
        "kdrama": "kdrama.svg",
    }
    for key, filename in logo_map.items():
        if key in low:
            svg_path = logos_dir / filename
            if svg_path.is_file():
                encoded = base64.b64encode(svg_path.read_bytes()).decode("ascii")
                return f"data:image/svg+xml;base64,{encoded}"

    safe_label = html.escape(name[:16])
    fallback_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 48" width="180" height="48">'
        f'<rect width="180" height="48" rx="8" fill="#0B0E14"/>'
        f'<text x="90" y="30" text-anchor="middle" font-family="Arial, sans-serif" '
        f'font-size="16" font-weight="700" fill="{accent_color}">{safe_label}</text></svg>'
    )
    encoded = base64.b64encode(fallback_svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def normalize_dataframe(df: pd.DataFrame, source_name: str) -> pd.DataFrame:
    normalized = df.copy()
    normalized.columns = [str(col).strip().lower() for col in normalized.columns]

    cols = set(normalized.columns)
    source_low = source_name.lower()

    # Handle IMDb schema (numeric rating + certificate maturity rating)
    if "certificate" in cols and "runtime" in cols:
        rename_map = {
            "certificate": "maturity_rating",
            "rating": "score",
            "runtime": "duration",
            "desc": "description",
            "genre": "listed_in",
            "year": "release_year",
        }
        normalized = normalized.rename(
            columns={k: v for k, v in rename_map.items() if k in normalized.columns}
        )
    # Handle MyDramaList K-Drama schema (KdramadatasetMDL.csv)
    elif "title" in cols and "aired" in cols and "original network" in cols and "score" in cols:
        rename_map = {
            "genres": "listed_in",
            "synopsis": "description",
            "directors": "director",
            "content rating": "maturity_rating",
            "original network": "original_network",
            "watch platforms": "watch_platforms",
            "aired": "date_added",
        }
        normalized = normalized.rename(
            columns={k: v for k, v in rename_map.items() if k in normalized.columns}
        )
        # Extract numeric score from strings like "9.4 (scored by 36,925 users)"
        raw_score = normalized["score"].astype(str)
        normalized["score"] = pd.to_numeric(
            raw_score.str.extract(r"(\d+(?:\.\d+)?)")[0],
            errors="coerce",
        )
        if "votes" not in normalized.columns:
            votes_str = raw_score.str.extract(r"scored by\s*([\d,]+)", flags=re.IGNORECASE)[0]
            normalized["votes"] = pd.to_numeric(votes_str.str.replace(",", "", regex=False), errors="coerce")
        if "release_year" not in normalized.columns and "date_added" in normalized.columns:
            normalized["release_year"] = pd.to_numeric(
                normalized["date_added"].astype(str).str.extract(r"(\d{4})")[0],
                errors="coerce",
            )
        if "type" not in normalized.columns:
            normalized["type"] = "TV Show"
    # Handle K-Drama schema (kdrama.csv)
    elif "name" in cols and "year of release" in cols and "content rating" in cols:
        rename_map = {
            "name": "title",
            "year of release": "release_year",
            "content rating": "maturity_rating",
            "rating": "score",
            "synopsis": "description",
            "genre": "listed_in",
            "original network": "original_network",
            "number of episodes": "episodes",
            "aired date": "date_added",
        }
        normalized = normalized.rename(
            columns={k: v for k, v in rename_map.items() if k in normalized.columns}
        )
        if "type" not in normalized.columns and "episodes" in normalized.columns:
            normalized["type"] = "TV Show"
    # Handle standard streaming title catalogs (Netflix, Amazon Prime, Disney+)
    elif "rating" in cols and "maturity_rating" not in cols:
        # Only treat 'rating' as maturity_rating if it looks non-numeric
        sample = normalized["rating"].dropna().astype(str).head(50)
        numeric_ratio = pd.to_numeric(sample, errors="coerce").notna().mean() if not sample.empty else 0.0
        if numeric_ratio > 0.7:
            normalized = normalized.rename(columns={"rating": "score"})
        else:
            normalized = normalized.rename(columns={"rating": "maturity_rating"})

    if "score" in normalized.columns:
        normalized["score"] = pd.to_numeric(normalized["score"], errors="coerce")

    if "votes" in normalized.columns:
        votes_cleaned = normalized["votes"].astype(str).str.replace(",", "", regex=False)
        normalized["votes"] = pd.to_numeric(votes_cleaned, errors="coerce")

    if "release_year" in normalized.columns:
        extracted_year = normalized["release_year"].astype(str).str.extract(r"(\d{4})")[0]
        normalized["release_year"] = pd.to_numeric(extracted_year, errors="coerce")

    if not any(c in normalized.columns for c in ("platform", "service", "provider")):
        inferred = infer_platform_from_filename(source_name)
        if inferred:
            normalized["platform"] = inferred
        elif "kdrama" in source_low:
            normalized["platform"] = "K-Drama"
        else:
            normalized["platform"] = Path(source_name).stem.replace("_", " ").title()

    if "type" in normalized.columns:
        normalized["type"] = normalize_content_type(normalized["type"])
    else:
        normalized["type"] = "Unknown"

    # Keep only canonical string formatting on text ID columns to avoid mixed types
    if "show_id" in normalized.columns:
        normalized["show_id"] = normalized["show_id"].astype("string")

    normalized["_source_file"] = source_name
    return normalized


@st.cache_data(show_spinner=False)
def load_local_csv(file_path: str, mtime: float) -> pd.DataFrame:
    _ = mtime  # cache key invalidation on file change
    raw = pd.read_csv(file_path)
    return normalize_dataframe(raw, Path(file_path).name)


def load_all_data(uploaded_files) -> tuple[pd.DataFrame, list[dict[str, object]], list[str]]:
    frames: list[pd.DataFrame] = []
    sources: list[dict[str, object]] = []
    errors: list[str] = []

    if uploaded_files:
        for file in uploaded_files:
            try:
                raw = pd.read_csv(file)
                if raw.empty:
                    errors.append(f"{file.name}: file has no rows.")
                    continue
                norm = normalize_dataframe(raw, file.name)
                frames.append(norm)
                sources.append(
                    {
                        "source": file.name,
                        "origin": "Uploaded",
                        "rows": len(norm),
                        "columns": len(raw.columns),
                        "missing_cells": int(raw.isna().sum().sum()),
                    }
                )
            except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError) as err:
                errors.append(f"{file.name}: could not read CSV ({err}).")
    else:
        data_dir = Path(__file__).resolve().parent / "data"
        default_files = sorted(data_dir.glob("*.csv")) if data_dir.is_dir() else []
        for csv_path in default_files:
            try:
                norm = load_local_csv(str(csv_path), csv_path.stat().st_mtime)
                if norm.empty:
                    errors.append(f"{csv_path.name}: file has no rows.")
                    continue
                raw_col_count = len([c for c in norm.columns if c != "_source_file"])
                frames.append(norm)
                sources.append(
                    {
                        "source": csv_path.name,
                        "origin": "Local data/",
                        "rows": len(norm),
                        "columns": raw_col_count,
                        "missing_cells": int(norm.drop(columns=["_source_file"]).isna().sum().sum()),
                    }
                )
            except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError) as err:
                errors.append(f"{csv_path.name}: could not read CSV ({err}).")

    if not frames:
        return pd.DataFrame(), sources, errors

    combined = pd.concat(frames, ignore_index=True, sort=False)
    return combined, sources, errors


def get_column(data: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    for candidate in candidates:
        if candidate in data.columns:
            return candidate
    return None


def explode_csv_column(series: pd.Series) -> pd.Series:
    cleaned = series.dropna().astype(str).str.split(",").explode().str.strip()
    return cleaned[(cleaned != "") & (cleaned.str.lower() != "nan")]


def parse_minutes(series: pd.Series) -> pd.Series:
    def _to_min(value: object) -> float | None:
        if pd.isna(value):
            return None
        text = str(value).lower()
        if "season" in text:
            return None
        hr_match = re.search(r"(\d+)\s*hr", text)
        min_match = re.search(r"(\d+)\s*min", text)
        if not hr_match and not min_match:
            return None
        total = 0
        if hr_match:
            total += int(hr_match.group(1)) * 60
        if min_match:
            total += int(min_match.group(1))
        return float(total) if total > 0 else None

    return series.map(_to_min).dropna()


def parse_seasons(series: pd.Series) -> pd.Series:
    extracted = series.dropna().astype(str).str.extract(r"(\d+)\s*season", flags=re.IGNORECASE)[0]
    return pd.to_numeric(extracted, errors="coerce").dropna()


def apply_chart_layout(
    fig: go.Figure,
    title: str | None = None,
    height: int = 360,
    show_legend: bool = True,
) -> go.Figure:
    show_grid = bool(st.session_state.get("show_chart_grid", True))
    fig.update_layout(
        height=height,
        paper_bgcolor="#141821",
        plot_bgcolor="#141821",
        font={"family": "Inter, sans-serif", "color": "#9AA1AF", "size": 12},
        margin={"l": 20, "r": 20, "t": 54 if title else 24, "b": 20},
        showlegend=show_legend,
        hovermode="closest",
        hoverlabel={
            "bgcolor": "#0D1017",
            "bordercolor": "rgba(255,255,255,0.14)",
            "font": {"family": "Inter, sans-serif", "size": 12, "color": "#F5F5F7"},
        },
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
            "font": {"color": "#C9CFDA", "size": 11},
        },
    )
    if title:
        fig.update_layout(
            title={
                "text": title,
                "x": 0.02,
                "xanchor": "left",
                "font": {"family": "Space Grotesk, sans-serif", "size": 16, "color": "#F5F5F7"},
            }
        )
    fig.update_xaxes(
        showgrid=False,
        zeroline=False,
        linecolor="rgba(255,255,255,0.08)",
        tickcolor="rgba(255,255,255,0.08)",
        tickfont={"color": "#8E95A5", "size": 11},
    )
    fig.update_yaxes(
        showgrid=show_grid,
        gridcolor="rgba(255,255,255,0.055)",
        zeroline=False,
        linecolor="rgba(255,255,255,0.06)",
        tickcolor="rgba(255,255,255,0.06)",
        tickfont={"color": "#8E95A5", "size": 11},
    )
    return fig


def section_heading(title: str, description: str) -> None:
    render_html(
        f"""
<div class="section-heading">
<div>
<h2>{html.escape(title)}</h2>
<p>{html.escape(description)}</p>
</div>
</div>
"""
    )


def render_kpi_grid(cards: list[tuple[str, str, str]], compact: bool = False) -> None:
    compact_class = " kpi-grid--compact" if compact else ""
    items_html = "".join(
        f'<div class="kpi-card">'
        f'<div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="kpi-value">{html.escape(value)}</div>'
        f'<div class="kpi-sub">{html.escape(sub)}</div>'
        f'</div>'
        for label, value, sub in cards
    )
    render_html(f'<div class="kpi-grid{compact_class}">{items_html}</div>')


def render_empty_state(message: str, detail: str = "") -> None:
    detail_html = f"<p>{html.escape(detail)}</p>" if detail else ""
    render_html(
        f'<div class="empty-state"><div><strong>{html.escape(message)}</strong>{detail_html}</div></div>'
    )


def _extract_genre_keyword(question_low: str, df: pd.DataFrame, genre_col: str | None) -> str | None:
    # Remove "k-drama" / "k drama" / "korean drama" so "drama" isn't treated as a separate genre filter
    cleaned_q = re.sub(r"\b(k-dramas?|k dramas?|korean dramas?|kdramas?)\b", "", question_low)
    common_genres = [
        "documentary", "documentaries", "thriller", "comedy", "comedies", "drama", "action",
        "horror", "romance", "romantic", "crime", "sci-fi", "science fiction", "animation",
        "anime", "family", "fantasy", "mystery", "adventure", "biography", "history", "music",
        "musical", "sport", "sports", "western", "reality", "kids", "children", "war",
        "independent", "suspense", "stand-up", "melodrama", "medical", "supernatural",
    ]
    for g in common_genres:
        if re.search(rf"\b{re.escape(g)}\b", cleaned_q):
            if g == "documentaries":
                return "documentary"
            if g == "comedies":
                return "comedy"
            if g == "romantic":
                return "romance"
            if g == "sports":
                return "sport"
            return g

    if genre_col and genre_col in df.columns:
        unique_tokens = explode_csv_column(df[genre_col]).str.lower().unique().tolist()
        for tok in sorted(unique_tokens, key=len, reverse=True):
            if len(tok) >= 4 and tok in cleaned_q:
                return tok
    return None


def _extract_platform_mention(question_low: str, df: pd.DataFrame, plat_col: str | None) -> str | None:
    if not plat_col or plat_col not in df.columns:
        return None
    platforms = sorted(df[plat_col].dropna().astype(str).unique().tolist(), key=len, reverse=True)
    for plat in platforms:
        p_low = plat.lower()
        if p_low in question_low:
            return plat
    aliases = {
        "prime": "Amazon Prime Video",
        "amazon": "Amazon Prime Video",
        "disney": "Disney+",
        "kdrama": "K-Drama",
        "k-drama": "K-Drama",
        "k drama": "K-Drama",
        "korean drama": "K-Drama",
        "netflix": "Netflix",
        "imdb": "IMDb",
    }
    for alias, target in aliases.items():
        if alias in question_low and target in platforms:
            return target
    return None


def answer_data_question(
    question: str,
    df: pd.DataFrame,
    cols: dict[str, str | None],
) -> dict[str, object]:
    """Deterministic, zero-hallucination natural-language analyst over loaded real CSVs."""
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
    director_col = cols.get("director")
    cast_col = cols.get("cast")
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

    # Detect explicit filters mentioned in the question
    type_filter = None
    if re.search(r"\bmovies?\b|\bfilms?\b", q_low) and not re.search(r"\btv\b|\bshows?\b|\bseries\b", q_low):
        type_filter = "Movie"
    elif re.search(r"\btv shows?\b|\bseries\b|\bshows?\b", q_low) and not re.search(r"\bmovies?\b|\bfilms?\b", q_low):
        type_filter = "TV Show"

    genre_kw = _extract_genre_keyword(q_low, df, genre_col)
    plat_filter = _extract_platform_mention(q_low, df, plat_col)

    # Intent 1: Growing / trending genres
    if genre_col and year_col and any(w in q_low for w in ("grow", "growing", "trending", "rising", "increase", "increasing", "emerging", "momentum")):
        work = df.copy()
        if plat_filter and plat_col:
            work = work[work[plat_col].astype(str) == plat_filter]
        if type_filter and type_col:
            work = work[work[type_col].astype(str).str.lower().str.contains("movie" if type_filter == "Movie" else "tv|show|series", regex=True, na=False)]

        work["_year"] = pd.to_numeric(work[year_col], errors="coerce")
        work = work.dropna(subset=["_year", genre_col])
        work["_year"] = work["_year"].astype(int)

        if not work.empty:
            max_year = int(work["_year"].max())
            # Use two balanced 5-year windows ending at max_year (excluding sparse future outliers)
            recent_start = max_year - 4
            prev_end = recent_start - 1
            prev_start = prev_end - 4

            recent_df = work[(work["_year"] >= recent_start) & (work["_year"] <= max_year)]
            prev_df = work[(work["_year"] >= prev_start) & (work["_year"] <= prev_end)]

            recent_counts = explode_csv_column(recent_df[genre_col]).value_counts()
            prev_counts = explode_csv_column(prev_df[genre_col]).value_counts()

            all_genres = sorted(set(recent_counts.index) | set(prev_counts.index))
            rows = []
            for g in all_genres:
                r = int(recent_counts.get(g, 0))
                p = int(prev_counts.get(g, 0))
                if r >= 25 and r > p:
                    diff = r - p
                    pct = ((r - p) / p * 100.0) if p > 0 else None
                    rows.append({
                        "Genre": g,
                        f"{prev_start}–{prev_end}": p,
                        f"{recent_start}–{max_year}": r,
                        "Net Growth": diff,
                        "Growth (%)": round(pct, 1) if pct is not None else None,
                    })

            if rows:
                growth_df = pd.DataFrame(rows).sort_values("Net Growth", ascending=False).head(10)
                top = growth_df.iloc[0]
                pct_text = f" (+{top['Growth (%)']:.1f}%)" if pd.notna(top["Growth (%)"]) else ""
                fig = px.bar(
                    growth_df,
                    x="Net Growth",
                    y="Genre",
                    orientation="h",
                    labels={"Genre": "", "Net Growth": f"Additional Titles ({recent_start}–{max_year} vs {prev_start}–{prev_end})"},
                    color="Net Growth",
                    color_continuous_scale=["#6D28D9", "#B44CFF", "#E50914"],
                )
                fig = apply_chart_layout(
                    fig,
                    title=f"Fastest-Growing Genres ({recent_start}–{max_year} vs {prev_start}–{prev_end})",
                    height=400,
                    show_legend=False,
                )
                fig.update_layout(coloraxis_showscale=False)
                fig.update_yaxes(autorange="reversed")
                fig.update_traces(hovertemplate="<b>%{y}</b><br>+%{x:,} net titles<extra></extra>")

                insights = [
                    f"**{top['Genre']}** added the most volume: **+{int(top['Net Growth']):,} titles**{pct_text} comparing `{recent_start}–{max_year}` to `{prev_start}–{prev_end}`.",
                    f"Top 3 by net title growth: **{', '.join(growth_df['Genre'].head(3).tolist())}**.",
                ]
                fastest_pct = growth_df.dropna(subset=["Growth (%)"]).sort_values("Growth (%)", ascending=False)
                if not fastest_pct.empty:
                    fp = fastest_pct.iloc[0]
                    insights.append(
                        f"Fastest relative jump among high-volume genres: **{fp['Genre']}** (+{fp['Growth (%)']:.1f}%, from {int(fp[f'{prev_start}–{prev_end}']):,} to {int(fp[f'{recent_start}–{max_year}']):,})."
                    )
                return {
                    "question": q,
                    "headline": f"Top growing genre: {top['Genre']}",
                    "answer": (
                        f"Comparing **{recent_start}–{max_year}** against the prior period **{prev_start}–{prev_end}** "
                        f"across the loaded real dataset{' (' + plat_filter + ')' if plat_filter else ''}, "
                        f"**{top['Genre']}** shows the largest growth with **+{int(top['Net Growth']):,}** additional titles{pct_text}."
                    ),
                    "insights": insights,
                    "fig": fig,
                    "table": growth_df,
                }

    # Intent 2: Country producing the most content
    if country_col and any(w in q_low for w in ("country", "countries", "nation", "region", "produces", "produce", "origin")):
        work = df.copy()
        if plat_filter and plat_col:
            work = work[work[plat_col].astype(str) == plat_filter]
        if type_filter and type_col:
            work = work[work[type_col].astype(str).str.lower().str.contains("movie" if type_filter == "Movie" else "tv|show|series", regex=True, na=False)]
        if genre_kw and genre_col:
            work = work[work[genre_col].fillna("").astype(str).str.contains(genre_kw, case=False, regex=False)]

        c_counts = explode_csv_column(work[country_col]).value_counts().head(12).reset_index(name="Titles")
        c_counts = c_counts.rename(columns={c_counts.columns[0]: "Country"})
        if not c_counts.empty:
            top = c_counts.iloc[0]
            tagged_rows = int(work[country_col].notna().sum())
            missing_rows = len(work) - tagged_rows
            share = (int(top["Titles"]) / tagged_rows * 100.0) if tagged_rows else 0.0
            runner = c_counts.iloc[1] if len(c_counts) > 1 else None

            fig = px.bar(
                c_counts,
                x="Titles",
                y="Country",
                orientation="h",
                labels={"Country": "", "Titles": "Titles"},
                color_discrete_sequence=["#E50914"],
            )
            fig = apply_chart_layout(fig, title="Top Content-Producing Countries", height=400, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} titles<extra></extra>")

            insights = [
                f"**{top['Country']}** leads with **{int(top['Titles']):,} titles** ({share:.1f}% of rows with country data).",
            ]
            if runner is not None:
                insights.append(f"Runner-up: **{runner['Country']}** with **{int(runner['Titles']):,} titles**.")
            if missing_rows > 0:
                insights.append(f"Note: **{missing_rows:,}** rows in the filtered dataset do not specify a country (left blank rather than estimated).")

            return {
                "question": q,
                "headline": f"Top country: {top['Country']} ({int(top['Titles']):,} titles)",
                "answer": (
                    f"**{top['Country']}** produces the most content in the loaded dataset "
                    f"with **{int(top['Titles']):,} tagged titles** ({share:.1f}% of {tagged_rows:,} rows that include country metadata)."
                ),
                "insights": insights,
                "fig": fig,
                "table": c_counts,
            }

    # Intent 2.5: Explicit Movies vs TV Shows comparison (checked before single-platform ranking)
    if type_col and plat_col and any(w in q_low for w in ("vs", "versus", "compare", "split", "mix")) and (
        "movie" in q_low or "tv" in q_low or "format" in q_low
    ):
        work = df[df[type_col].notna()].copy()
        if plat_filter:
            work = work[work[plat_col].astype(str) == plat_filter]
        comp = work.groupby([plat_col, type_col]).size().reset_index(name="Titles")
        fig = px.bar(
            comp,
            x=plat_col,
            y="Titles",
            color=type_col,
            barmode="group",
            color_discrete_sequence=["#E50914", "#B44CFF", "#2F80ED"],
        )
        fig = apply_chart_layout(fig, title="Movies vs TV Shows by Platform", height=380, show_legend=True)
        total_typed = len(work)
        type_totals = work[type_col].value_counts()
        top_type = str(type_totals.index[0])
        top_cnt = int(type_totals.iloc[0])
        return {
            "question": q,
            "headline": f"{top_type} dominates ({top_cnt / total_typed * 100:.1f}%)",
            "answer": (
                f"Across **{total_typed:,}** titles with format metadata, **{top_type}** accounts for "
                f"**{top_cnt:,} titles ({top_cnt / total_typed * 100:.1f}%)**."
            ),
            "insights": [
                "Datasets without a `type` column (such as IMDb) are excluded from the format split.",
            ],
            "fig": fig,
            "table": comp,
        }

    # Intent 3: Platform with most [genre] / [type] content
    if plat_col and any(w in q_low for w in ("platform", "service", "streaming", "which has the most", "most thriller", "most horror", "most comedy", "most action", "most drama", "most documentary")):
        if not any(w in q_low for w in ("score", "highest rated", "average score", "best rated")):
            work = df.copy()
            filter_parts: list[str] = []
            if genre_kw and genre_col:
                work = work[work[genre_col].fillna("").astype(str).str.contains(genre_kw, case=False, regex=False)]
                filter_parts.append(genre_kw.title())
            if type_filter and type_col:
                pattern = "movie" if type_filter == "Movie" else "tv|show|series"
                work = work[work[type_col].fillna("").astype(str).str.lower().str.contains(pattern, regex=True, na=False)]
                filter_parts.append(f"{type_filter}s")

            p_counts = work[plat_col].fillna("Unknown").astype(str).value_counts().reset_index(name="Titles")
            p_counts = p_counts.rename(columns={p_counts.columns[0]: "Platform"})
            if not p_counts.empty:
                total_matches = int(p_counts["Titles"].sum())
                top = p_counts.iloc[0]
                top_share = (int(top["Titles"]) / total_matches * 100.0) if total_matches else 0.0
                label = " ".join(filter_parts) if filter_parts else "titles"

                color_map = {str(p): platform_meta(str(p), i)[0] for i, p in enumerate(p_counts["Platform"])}
                fig = px.bar(
                    p_counts,
                    x="Platform",
                    y="Titles",
                    color="Platform",
                    color_discrete_map=color_map,
                    labels={"Platform": "", "Titles": label.title()},
                )
                fig = apply_chart_layout(
                    fig,
                    title=f"{label.title()} by Platform",
                    height=380,
                    show_legend=False,
                )
                fig.update_traces(hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>")

                insights = [
                    f"**{top['Platform']}** holds **{int(top['Titles']):,}** out of **{total_matches:,}** matching {label.lower()} (**{top_share:.1f}%** share).",
                ]
                if len(p_counts) > 1:
                    r = p_counts.iloc[1]
                    lead = int(top["Titles"]) - int(r["Titles"])
                    insights.append(f"Ahead of **{r['Platform']}** ({int(r['Titles']):,}) by **{lead:,} titles**.")
                if genre_kw and type_filter == "Movie":
                    insights.append("Note: Platforms without a `type` column (such as IMDb) are excluded from strict Movie-only counts to avoid guessing labels.")

                return {
                    "question": q,
                    "headline": f"{top['Platform']} leads with {int(top['Titles']):,} {label.lower()}",
                    "answer": (
                        f"**{top['Platform']}** has the most **{label.lower()}** with **{int(top['Titles']):,} titles** "
                        f"({top_share:.1f}% of the {total_matches:,} matching titles across all loaded datasets)."
                    ),
                    "insights": insights,
                    "fig": fig,
                    "table": p_counts,
                }

    # Intent 4: Highest rated / scores
    if score_col and any(w in q_low for w in ("score", "highest rated", "top rated", "best", "average rating", "highest rating", "rated")):
        work = df[df[score_col].notna()].copy()
        if plat_filter and plat_col:
            work = work[work[plat_col].astype(str) == plat_filter]
        if genre_kw and genre_col:
            work = work[work[genre_col].fillna("").astype(str).str.contains(genre_kw, case=False, regex=False)]
        if type_filter and type_col:
            pattern = "movie" if type_filter == "Movie" else "tv|show|series"
            work = work[work[type_col].fillna("").astype(str).str.lower().str.contains(pattern, regex=True, na=False)]

        if not work.empty:
            if plat_col and any(w in q_low for w in ("platform", "average", "compare", "which has")):
                grp = (
                    work.groupby(plat_col)[score_col]
                    .agg(["mean", "count", "max"])
                    .reset_index()
                    .rename(columns={plat_col: "Platform", "mean": "Avg Score", "count": "Rated Titles", "max": "Max Score"})
                    .sort_values("Avg Score", ascending=False)
                )
                grp["Avg Score"] = grp["Avg Score"].round(2)
                top = grp.iloc[0]
                fig = px.bar(
                    grp,
                    x="Platform",
                    y="Avg Score",
                    color="Platform",
                    color_discrete_map={str(p): platform_meta(str(p), i)[0] for i, p in enumerate(grp["Platform"])},
                )
                fig = apply_chart_layout(fig, title="Average User Score by Platform (0–10)", height=360, show_legend=False)
                fig.update_yaxes(range=[0, 10])
                return {
                    "question": q,
                    "headline": f"Highest avg score: {top['Platform']} ({top['Avg Score']:.2f}/10)",
                    "answer": (
                        f"Among datasets with real numeric scores, **{top['Platform']}** has the highest average score at "
                        f"**{top['Avg Score']:.2f} / 10** across **{int(top['Rated Titles']):,} rated titles**."
                    ),
                    "insights": [
                        f"Only datasets with numeric user ratings (e.g., IMDb, K-Drama) are included in score comparisons.",
                        f"Highest single score in this slice: **{grp['Max Score'].max():.1f} / 10**.",
                    ],
                    "fig": fig,
                    "table": grp,
                }

            show_cols = [c for c in (title_col, plat_col, year_col, score_col) if c and c in work.columns]
            top_tbl = work[show_cols].sort_values(score_col, ascending=False).head(12)
            fig = px.histogram(
                work[score_col],
                nbins=20,
                labels={"value": "User Score (0–10)", "count": "Titles"},
                color_discrete_sequence=["#F5C518"],
            )
            fig = apply_chart_layout(
                fig,
                title=f"Score Distribution (avg {work[score_col].mean():.2f} / 10)",
                height=340,
                show_legend=False,
            )
            best_title = str(top_tbl.iloc[0][title_col]) if title_col else "Top title"
            best_score = float(top_tbl.iloc[0][score_col])
            return {
                "question": q,
                "headline": f"Top rated: {best_title} ({best_score:.1f}/10)",
                "answer": (
                    f"Across **{len(work):,}** matching titles with real numeric scores, the average score is "
                    f"**{work[score_col].mean():.2f} / 10** and the highest-rated title is **{best_title}** (**{best_score:.1f} / 10**)."
                ),
                "insights": [
                    f"Score range: **{work[score_col].min():.1f}** to **{work[score_col].max():.1f}**.",
                ],
                "fig": fig,
                "table": top_tbl,
            }

    # Intent 5: Movies vs TV Shows comparison
    if type_col and plat_col and any(w in q_low for w in ("movie", "tv", "show", "format", "vs", "compare", "split", "mix")):
        work = df[df[type_col].notna()].copy()
        if plat_filter:
            work = work[work[plat_col].astype(str) == plat_filter]
        comp = work.groupby([plat_col, type_col]).size().reset_index(name="Titles")
        fig = px.bar(
            comp,
            x=plat_col,
            y="Titles",
            color=type_col,
            barmode="group",
            color_discrete_sequence=["#E50914", "#B44CFF", "#2F80ED"],
        )
        fig = apply_chart_layout(fig, title="Movies vs TV Shows by Platform", height=380, show_legend=True)
        total_typed = len(work)
        type_totals = work[type_col].value_counts()
        top_type = str(type_totals.index[0])
        top_cnt = int(type_totals.iloc[0])
        return {
            "question": q,
            "headline": f"{top_type} dominates ({top_cnt / total_typed * 100:.1f}%)",
            "answer": (
                f"Across **{total_typed:,}** titles with format metadata, **{top_type}** accounts for "
                f"**{top_cnt:,} titles ({top_cnt / total_typed * 100:.1f}%)**."
            ),
            "insights": [
                f"Datasets without a `type` column (such as IMDb) are excluded from the format split.",
            ],
            "fig": fig,
            "table": comp,
        }

    # Intent 6: Peak release year / timeline
    if year_col and any(w in q_low for w in ("year", "peak", "when", "timeline", "history", "over time", "oldest", "newest", "release")):
        work = df.copy()
        if plat_filter and plat_col:
            work = work[work[plat_col].astype(str) == plat_filter]
        years = pd.to_numeric(work[year_col], errors="coerce").dropna().astype(int)
        y_counts = years.value_counts().sort_index().reset_index(name="Titles")
        y_counts = y_counts.rename(columns={y_counts.columns[0]: "Year"})
        if not y_counts.empty:
            peak_row = y_counts.loc[y_counts["Titles"].idxmax()]
            fig = px.area(y_counts, x="Year", y="Titles")
            fig = apply_chart_layout(fig, title="Titles Released Over Time", height=370, show_legend=False)
            fig.update_traces(
                line={"color": "#E50914", "width": 2.5},
                fill="tozeroy",
                fillgradient={
                    "type": "vertical",
                    "colorscale": [[0.0, "rgba(229,9,20,0.02)"], [1.0, "rgba(229,9,20,0.34)"]],
                },
            )
            return {
                "question": q,
                "headline": f"Peak release year: {int(peak_row['Year'])} ({int(peak_row['Titles']):,} titles)",
                "answer": (
                    f"The loaded catalog spans **{int(years.min())}** to **{int(years.max())}** "
                    f"with a peak in **{int(peak_row['Year'])}** (**{int(peak_row['Titles']):,} titles**)."
                ),
                "insights": [
                    f"Average release year: **{years.mean():.0f}**; median: **{years.median():.0f}**.",
                ],
                "fig": fig,
                "table": y_counts.sort_values("Titles", ascending=False).head(10),
            }

    # Intent 7: Maturity rating distribution
    if rating_col and any(w in q_low for w in ("maturity", "certificate", "age", "tv-ma", "pg-13", "r rated", "tv-14")):
        work = df.copy()
        if plat_filter and plat_col:
            work = work[work[plat_col].astype(str) == plat_filter]
        r_counts = work[rating_col].dropna().astype(str).value_counts().head(12).reset_index(name="Titles")
        r_counts = r_counts.rename(columns={r_counts.columns[0]: "Maturity Rating"})
        if not r_counts.empty:
            top = r_counts.iloc[0]
            fig = px.bar(r_counts, x="Maturity Rating", y="Titles", color_discrete_sequence=["#2F80ED"])
            fig = apply_chart_layout(fig, title="Top Maturity Ratings", height=360, show_legend=False)
            return {
                "question": q,
                "headline": f"Most common rating: {top['Maturity Rating']} ({int(top['Titles']):,})",
                "answer": f"**{top['Maturity Rating']}** is the most frequent maturity rating with **{int(top['Titles']):,} titles**.",
                "insights": [f"Covers {int(work[rating_col].notna().sum()):,} rows with rating metadata."],
                "fig": fig,
                "table": r_counts,
            }

    # Intent 8: Keyword search across title / director / cast / genre / description
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "have", "has", "are", "was", "were",
        "what", "which", "who", "how", "many", "most", "show", "tell", "about", "list", "find",
        "give", "top", "best", "all", "into", "more", "than", "does", "platform", "content",
    }
    terms = [t for t in re.findall(r"[a-zA-Z0-9]+", q_low) if len(t) >= 3 and t not in stopwords]
    search_cols = [c for c in (title_col, director_col, cast_col, genre_col, desc_col) if c and c in df.columns]
    if terms and search_cols:
        mask = pd.Series(False, index=df.index)
        for col in search_cols:
            col_s = df[col].fillna("").astype(str)
            for term in terms[:3]:
                mask = mask | col_s.str.contains(term, case=False, regex=False)
        hits = df[mask]
        if not hits.empty:
            show_cols = [c for c in (title_col, plat_col, type_col, year_col, score_col) if c and c in hits.columns]
            fig = None
            if plat_col:
                p_hits = hits[plat_col].fillna("Unknown").astype(str).value_counts().reset_index(name="Matches")
                p_hits = p_hits.rename(columns={p_hits.columns[0]: "Platform"})
                fig = px.bar(p_hits, x="Platform", y="Matches", color_discrete_sequence=["#B44CFF"])
                fig = apply_chart_layout(fig, title=f"Matches for '{', '.join(terms[:3])}' by Platform", height=320, show_legend=False)
            return {
                "question": q,
                "headline": f"Found {len(hits):,} matching titles",
                "answer": f"Found **{len(hits):,} real titles** matching keywords: **{', '.join(terms[:3])}**.",
                "insights": ["Try asking about a platform, country, growing genres, movies vs TV shows, or highest-rated titles for deeper analytics."],
                "fig": fig,
                "table": hits[show_cols].head(15) if show_cols else None,
            }

    return {
        "question": q,
        "headline": "I couldn't map that question to a chart yet",
        "answer": (
            "Ask StreamScope analyzes your real loaded CSV datasets directly without inventing answers. "
            "Try one of the example questions above — for example asking which platform has the most "
            "thriller movies, which country produces the most content, or which genres are growing."
        ),
        "insights": [
            f"Currently loaded: **{len(df):,} real titles** across **{df[plat_col].nunique() if plat_col else 1} platforms**."
        ],
        "fig": None,
        "table": None,
    }


load_css()
init_state()

with st.sidebar:
    render_html(
        """
<div class="brand">
<div class="brand-mark">
<div class="brand-icon">S</div>
<div class="brand-name">Stream<span>Scope</span></div>
</div>
<div class="brand-tagline">Streaming Intelligence</div>
</div>
"""
    )

    render_html('<div class="nav-section-label">Menu</div>')
    NAV_LABELS = {
        "Overview": "◈  Overview",
        "Ask StreamScope": "✦  Ask StreamScope",
        "Platform Explorer": "⊞  Platform Explorer",
        "Content Analysis": "▤  Content Analysis",
        "Platform Comparison": "⇄  Platform Comparison",
        "Insights": "◎  Insights",
        "Settings": "⚙  Settings",
    }
    page = st.radio(
        "Navigation",
        list(NAV_LABELS.keys()),
        format_func=lambda item: NAV_LABELS[item],
        label_visibility="collapsed",
    )

    st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)

    uploaded_files = st.file_uploader(
        "Upload CSV Dataset(s)",
        type=["csv"],
        accept_multiple_files=True,
        help="Upload one or more streaming catalog CSV files. Leave empty to use real CSV files in StreamScope/data/.",
    )

data, data_sources, load_errors = load_all_data(uploaded_files)

for err in load_errors:
    st.sidebar.warning(err)

platform_column = get_column(data, ("platform", "service", "provider")) if not data.empty else None
type_column = get_column(data, ("type", "content_type", "category")) if not data.empty else None
genre_column = get_column(data, ("genre", "listed_in", "genres")) if not data.empty else None
country_column = get_column(data, ("country", "country_origin", "origin")) if not data.empty else None
year_column = get_column(data, ("release_year", "year", "year_added")) if not data.empty else None
rating_column = get_column(data, ("maturity_rating", "rating", "age_rating")) if not data.empty else None
score_column = get_column(data, ("score",)) if not data.empty else None
duration_column = get_column(data, ("duration", "runtime", "length")) if not data.empty else None
title_column = get_column(data, ("title", "name", "show_title")) if not data.empty else None
director_column = get_column(data, ("director", "directors")) if not data.empty else None
cast_column = get_column(data, ("cast", "actors")) if not data.empty else None
date_added_column = get_column(data, ("date_added", "added_date")) if not data.empty else None

filtered_data = data.copy()

with st.sidebar:
    if not data.empty:
        platform_options = (
            sorted(data[platform_column].dropna().astype(str).unique().tolist())
            if platform_column
            else []
        )
        platform_filter = st.selectbox(
            "Platform",
            ["All Platforms", *platform_options],
        )
        if platform_filter != "All Platforms" and platform_column:
            filtered_data = filtered_data[
                filtered_data[platform_column].astype(str) == platform_filter
            ].copy()

        if year_column:
            all_years = pd.to_numeric(filtered_data[year_column], errors="coerce")
            valid_years = all_years.dropna()
            missing_year_count = int(all_years.isna().sum())
            if not valid_years.empty:
                min_year, max_year = int(valid_years.min()), int(valid_years.max())
                if min_year < max_year:
                    year_range = st.slider(
                        "Release Year",
                        min_value=min_year,
                        max_value=max_year,
                        value=(min_year, max_year),
                    )
                    # Only drop missing-year rows when the user actively narrows the slider
                    if year_range != (min_year, max_year):
                        filtered_data = filtered_data[
                            (all_years >= year_range[0]) & (all_years <= year_range[1])
                        ].copy()
                    elif missing_year_count > 0:
                        st.caption(f"Includes {missing_year_count:,} titles with no release year.")

        st.markdown('<div class="sidebar-divider"></div>', unsafe_allow_html=True)
        source_names = ", ".join(str(s["source"]) for s in data_sources[:3])
        if len(data_sources) > 3:
            source_names += f" +{len(data_sources) - 3} more"
        render_html(
            f"""
<div class="sidebar-status">
<div class="sidebar-status-dot"></div>
<div>
<div class="sidebar-status-title">{len(filtered_data):,} / {len(data):,} titles</div>
<div class="sidebar-status-sub">{html.escape(source_names)}</div>
</div>
</div>
"""
        )
    else:
        st.caption("No CSV loaded. Add a file to `StreamScope/data/` or upload one above.")


if data.empty and page != "Settings":
    render_html(
        """
<section class="hero">
<div class="hero-eyebrow">Streaming Intelligence Platform</div>
<h1>No Dataset Loaded.</h1>
<p class="hero-subtitle">Upload one or more CSV catalog files in the sidebar (or place them in <code>StreamScope/data/</code>) to explore real streaming data. No placeholder data is shown.</p>
</section>
"""
    )
    render_empty_state(
        "Waiting for a real CSV dataset",
        "Supported columns include title, type, platform, listed_in/genre, country, release_year, rating, and duration.",
    )
    st.stop()


# ---------------------------------------------------------------------------
# OVERVIEW & INTERACTIVE PLATFORM INTELLIGENCE VIEW
# ---------------------------------------------------------------------------
if page == "Overview":
    selected_plat = st.session_state.get("selected_platform")
    available_platforms = (
        sorted(data[platform_column].dropna().astype(str).unique().tolist())
        if platform_column
        else []
    )
    if selected_plat not in available_platforms:
        selected_plat = None
        st.session_state["selected_platform"] = None

    # Scope active view strictly to the selected platform when drilled in
    if selected_plat and platform_column:
        view_data = data[data[platform_column].astype(str) == selected_plat].copy()
        plat_color, plat_desc = platform_meta(selected_plat, 0)
        plat_category = get_platform_category(selected_plat)
        plat_logo_uri = get_platform_logo_uri(selected_plat, plat_color)

        nav_left, nav_right = st.columns([1.2, 2.8])
        with nav_left:
            if st.button("← Back to Overview", key="back_to_overview", width="stretch"):
                st.session_state["selected_platform"] = None
                st.rerun()
        with nav_right:
            switched = st.selectbox(
                "Switch platform",
                available_platforms,
                index=available_platforms.index(selected_plat),
                label_visibility="collapsed",
                key="switch_platform_select",
            )
            if switched != selected_plat:
                st.session_state["selected_platform"] = switched
                st.rerun()

        if selected_plat == "Netflix":
            render_netflix_dashboard(
                netflix_df=view_data,
                logo_uri=plat_logo_uri,
                render_html=render_html,
                render_kpi_grid=render_kpi_grid,
                section_heading=section_heading,
                render_empty_state=render_empty_state,
                apply_chart_layout=apply_chart_layout,
                compact_metrics=bool(st.session_state["compact_metrics"]),
            )
            st.stop()

        render_html(
            f"""
<section class="hero hero--compact platform-hero" style="border-color:{plat_color}44;">
<div class="platform-hero-row">
<img class="platform-hero-logo" src="{plat_logo_uri}" alt="{html.escape(selected_plat)} logo" />
<div>
<div class="hero-pill"><span class="hero-pill-dot" style="background:{plat_color};box-shadow:0 0 8px {plat_color};"></span>{html.escape(plat_category)} · {len(view_data):,} Titles</div>
<h1>{html.escape(selected_plat)} Intelligence</h1>
<p class="hero-subtitle">{html.escape(plat_desc)}</p>
</div>
</div>
</section>
"""
        )
    else:
        view_data = filtered_data.copy()
        total_titles_all = len(view_data)
        platform_count_all = (
            int(view_data[platform_column].dropna().nunique())
            if platform_column
            else 0
        )
        source_badge = (
            f"{platform_count_all} Platform{'s' if platform_count_all != 1 else ''} · {total_titles_all:,} Titles"
        )
        render_html(
            f"""
<section class="hero">
<div class="hero-pill"><span class="hero-pill-dot"></span>{html.escape(source_badge)}</div>
<div class="hero-eyebrow">Streaming Intelligence Platform</div>
<h1>Understand What the World Watches.</h1>
<p class="hero-subtitle">Explore, filter, and uncover real patterns directly from your loaded streaming catalog datasets.</p>
</section>
"""
        )

    total_titles = len(view_data)
    if type_column:
        type_norm = normalize_content_type(view_data[type_column])
        movies_count = int((type_norm == "Movie").sum())
        tv_count = int((type_norm == "TV Show").sum())
        unknown_count = int((type_norm == "Unknown").sum())
        movie_pct = (movies_count / total_titles * 100) if total_titles else 0.0
        tv_pct = (tv_count / total_titles * 100) if total_titles else 0.0
        unk_pct = (unknown_count / total_titles * 100) if total_titles else 0.0
        format_value = f"{movies_count:,} / {tv_count:,}"
        if unknown_count > 0:
            format_sub = f"{movie_pct:.1f}% Movies · {tv_pct:.1f}% TV · {unk_pct:.1f}% Unknown"
        else:
            format_sub = f"{movie_pct:.1f}% Movies · {tv_pct:.1f}% TV"
    else:
        format_value = "—"
        format_sub = "No type column"

    if year_column:
        numeric_years = pd.to_numeric(view_data[year_column], errors="coerce").dropna()
        if not numeric_years.empty:
            avg_year = f"{numeric_years.mean():.0f}"
            year_sub = f"Span: {int(numeric_years.min())}–{int(numeric_years.max())}"
        else:
            avg_year = "—"
            year_sub = "No valid years"
    else:
        avg_year = "—"
        year_sub = "No year column"

    if selected_plat and score_column and not view_data[score_column].dropna().empty:
        scores_valid = pd.to_numeric(view_data[score_column], errors="coerce").dropna()
        fourth_label = "Average Score"
        fourth_value = f"{scores_valid.mean():.2f} / 10"
        fourth_sub = f"{len(scores_valid):,} rated titles"
    elif country_column:
        unique_countries = int(explode_csv_column(view_data[country_column]).nunique())
        fourth_label = "Countries Represented"
        fourth_value = f"{unique_countries:,}"
        missing_countries = int(view_data[country_column].isna().sum())
        fourth_sub = f"{missing_countries:,} rows unspecified" if missing_countries else "All rows tagged"
    else:
        fourth_label = "Countries Represented"
        fourth_value = "—"
        fourth_sub = "No country column"

    kpi_cards = [
        ("Total Titles", f"{total_titles:,}", f"{selected_plat} dataset" if selected_plat else f"From {len(data_sources)} CSV file{'s' if len(data_sources) != 1 else ''}"),
        ("Movies vs TV", format_value, format_sub),
        ("Average Release Year", avg_year, year_sub),
        (fourth_label, fourth_value, fourth_sub),
    ]
    render_kpi_grid(kpi_cards, compact=bool(st.session_state["compact_metrics"]))

    # Interactive Platform Selection Cards (only on main Overview homepage)
    if not selected_plat and platform_column:
        section_heading(
            "Explore Streaming Platforms",
            "Choose a platform to uncover its content intelligence.",
        )
        platform_counts = (
            view_data[platform_column]
            .fillna("Unknown")
            .astype(str)
            .value_counts()
        )
        plat_items = list(platform_counts.items())
        n_cols = min(max(len(plat_items), 1), 3)
        grid_cols = st.columns(n_cols)

        for idx, (plat_name, plat_total) in enumerate(plat_items):
            p_name = str(plat_name)
            color, desc = platform_meta(p_name, idx)
            category = get_platform_category(p_name)
            logo_uri = get_platform_logo_uri(p_name, color)
            plat_slice = view_data[view_data[platform_column].fillna("Unknown").astype(str) == p_name]

            if type_column:
                pt_norm = normalize_content_type(plat_slice[type_column])
                pm = int((pt_norm == "Movie").sum())
                ptv = int((pt_norm == "TV Show").sum())
                punk = int((pt_norm == "Unknown").sum())
                if pm == 0 and ptv == 0 and punk > 0:
                    breakdown = f"{punk:,} Unknown (no type column)"
                elif punk > 0:
                    breakdown = f"{pm:,} Movies · {ptv:,} TV · {punk:,} Unknown"
                else:
                    breakdown = f"{pm:,} Movies · {ptv:,} TV"
            else:
                breakdown = "Format data unavailable"

            share = (plat_total / total_titles * 100) if total_titles else 0.0
            badge_class = "plat-badge--source" if "Ratings" in category else "plat-badge--stream"

            with grid_cols[idx % n_cols]:
                render_html(
                    f"""
<article class="platform-card platform-card--logo-only">
<img class="platform-logo-img--large" src="{logo_uri}" alt="{html.escape(p_name)} logo" />
</article>
"""
                )
                if st.button("Explore Platform →", key=f"explore_plat_{idx}_{p_name}", width="stretch"):
                    st.session_state["selected_platform"] = p_name
                    st.rerun()

    section_heading(
        "Catalog Signals",
        f"Format distribution and release momentum across {selected_plat}." if selected_plat else "Format distribution and release momentum across the selected catalog.",
    )

    chart_one, chart_two = st.columns([1, 1.35])
    with chart_one:
        if type_column and not view_data.empty:
            type_counts = (
                normalize_content_type(view_data[type_column])
                .value_counts()
                .reset_index(name="count")
            )
            type_counts = type_counts.rename(columns={type_counts.columns[0]: "content_type"})
            fig = px.pie(
                type_counts,
                names="content_type",
                values="count",
                hole=0.70,
                color_discrete_sequence=["#E50914", "#B44CFF", "#6B7280"],
            )
            fig = apply_chart_layout(fig, title="Movies vs TV Shows", height=360, show_legend=True)
            fig.update_traces(
                textinfo="percent",
                textfont={"color": "#F5F5F7", "size": 12},
                marker={"line": {"color": "#141821", "width": 3}},
                hovertemplate="<b>%{label}</b><br>%{value:,} titles (%{percent})<extra></extra>",
            )
            fig.add_annotation(
                text=f"<b>{total_titles:,}</b><br><span style='font-size:11px;color:#8E95A5'>titles</span>",
                x=0.5,
                y=0.5,
                showarrow=False,
                font={"family": "Space Grotesk, sans-serif", "size": 20, "color": "#F5F5F7"},
            )
            st.plotly_chart(fig, width="stretch")
        else:
            render_empty_state("No content-type column detected.")

    with chart_two:
        if st.session_state["show_release_insights"]:
            if year_column and not view_data.empty:
                year_counts = (
                    pd.to_numeric(view_data[year_column], errors="coerce")
                    .dropna()
                    .astype(int)
                    .value_counts()
                    .sort_index()
                    .reset_index(name="count")
                )
                year_counts = year_counts.rename(columns={year_counts.columns[0]: "year"})
                if not year_counts.empty:
                    line_color = platform_meta(selected_plat, 0)[0] if selected_plat else "#E50914"
                    fig = px.area(
                        year_counts,
                        x="year",
                        y="count",
                        labels={"year": "Release Year", "count": "Titles"},
                    )
                    fig = apply_chart_layout(fig, title="Content Released by Year", height=360, show_legend=False)
                    fig.update_traces(
                        line={"color": line_color, "width": 2.5},
                        fill="tozeroy",
                        fillgradient={
                            "type": "vertical",
                            "colorscale": [
                                [0.0, "rgba(229, 9, 20, 0.02)"],
                                [1.0, "rgba(229, 9, 20, 0.30)"],
                            ],
                        },
                        hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>",
                    )
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No valid release-year values found.")
            else:
                render_empty_state("No release-year column detected.")
        elif genre_column and not view_data.empty:
            top_g = (
                explode_csv_column(view_data[genre_column])
                .value_counts()
                .head(8)
                .reset_index(name="count")
            )
            top_g = top_g.rename(columns={top_g.columns[0]: "genre"})
            fig = px.bar(
                top_g,
                x="count",
                y="genre",
                orientation="h",
                labels={"genre": "", "count": "Titles"},
                color_discrete_sequence=["#B44CFF"],
            )
            fig = apply_chart_layout(fig, title="Top Genres", height=360, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# ASK STREAMSCOPE — AI DATA ANALYST
# ---------------------------------------------------------------------------
elif page == "Ask StreamScope":
    render_html(
        f"""
<section class="hero hero--compact">
<div class="hero-pill"><span class="hero-pill-dot"></span>Real-Data Analyst · {len(data):,} Titles</div>
<div class="hero-eyebrow">Ask StreamScope · AI Data Analyst</div>
<h1>Ask Your Catalog Anything.</h1>
<p class="hero-subtitle">Ask natural-language questions across all loaded datasets. Every explanation, chart, and insight is computed directly from real CSV data — never guessed or fabricated.</p>
</section>
"""
    )

    analyst_cols = {
        "platform": platform_column,
        "type": type_column,
        "genre": genre_column,
        "country": country_column,
        "year": year_column,
        "rating": rating_column,
        "score": score_column,
        "title": title_column,
        "director": director_column,
        "cast": cast_column,
        "duration": duration_column,
    }

    st.caption("Try a quick question:")
    suggested = [
        "Which platform has the most thriller movies?",
        "Which country produces the most content?",
        "What genres are growing?",
        "How many Indian movies are on Netflix?",
        "Who are the top directors on Netflix?",
        "What are the top rated K-Dramas?",
    ]
    chip_cols = st.columns(3)
    for idx, prompt_text in enumerate(suggested):
        if chip_cols[idx % 3].button(prompt_text, key=f"chip_{idx}", width="stretch"):
            st.session_state["pending_question"] = prompt_text

    control_left, control_mid, control_right = st.columns([3.2, 1.3, 0.9])
    with control_left:
        typed_question = st.chat_input("Ask anything about your streaming data...")
    with control_mid:
        use_sidebar_filter = st.toggle(
            "Apply sidebar filters",
            value=False,
            help="Off by default so cross-platform questions compare all loaded datasets.",
        )
    with control_right:
        if st.button("Clear History", width="stretch"):
            st.session_state["analyst_history"] = []
            st.session_state["pending_question"] = None
            st.rerun()

    active_question = typed_question or st.session_state.pop("pending_question", None)
    if active_question:
        target_df = filtered_data if use_sidebar_filter else data
        result = answer_question(
            active_question,
            target_df,
            analyst_cols,
            platform_color_fn=platform_meta,
            apply_chart_layout=apply_chart_layout,
        )
        st.session_state["analyst_history"].insert(0, result)

    history = st.session_state["analyst_history"]
    if not history:
        render_empty_state(
            "Ask a question above or click a prompt chip to start.",
            "Example: 'Which platform has the most thriller movies?' or 'What genres are growing?'",
        )
    else:
        for i, item in enumerate(history):
            with st.container(border=True):
                st.markdown(f"**Q:** {item['question']}")
                st.markdown(f"### {item['headline']}")
                st.markdown(str(item["answer"]))
                if item.get("insights"):
                    for bullet in item["insights"]:
                        st.markdown(f"- {bullet}")
                if item.get("fig") is not None:
                    st.plotly_chart(item["fig"], width="stretch", key=f"analyst_chart_{i}")
                if item.get("table") is not None and not item["table"].empty:
                    with st.expander("View underlying data table", expanded=(i == 0)):
                        st.dataframe(item["table"], width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# PLATFORM EXPLORER
# ---------------------------------------------------------------------------
elif page == "Platform Explorer":
    render_html(
        """
<section class="hero hero--compact">
<div class="hero-eyebrow">Platform Intelligence</div>
<h1>Explore the Catalog.</h1>
<p class="hero-subtitle">Search, filter, inspect, and export real titles from the loaded dataset.</p>
</section>
"""
    )

    explorer_df = filtered_data.copy()

    filter_col1, filter_col2, filter_col3 = st.columns([2.2, 1, 1])
    with filter_col1:
        search_query = st.text_input(
            "Search titles, cast, director or description",
            placeholder="e.g. documentary, Nolan, India, comedy...",
        )
    with filter_col2:
        if type_column:
            type_opts = ["All Types", *sorted(explorer_df[type_column].dropna().astype(str).unique().tolist())]
            selected_type = st.selectbox("Type", type_opts)
        else:
            selected_type = "All Types"
    with filter_col3:
        if rating_column:
            rating_opts = ["All Ratings", *sorted(explorer_df[rating_column].dropna().astype(str).unique().tolist())]
            selected_rating = st.selectbox("Rating", rating_opts)
        else:
            selected_rating = "All Ratings"

    if selected_type != "All Types" and type_column:
        explorer_df = explorer_df[explorer_df[type_column].astype(str) == selected_type]
    if selected_rating != "All Ratings" and rating_column:
        explorer_df = explorer_df[explorer_df[rating_column].astype(str) == selected_rating]

    if search_query.strip():
        q = search_query.strip()
        searchable = [
            col
            for col in (title_column, director_column, cast_column, genre_column, country_column, "description")
            if col and col in explorer_df.columns
        ]
        if searchable:
            mask = pd.Series(False, index=explorer_df.index)
            for col in searchable:
                mask = mask | explorer_df[col].fillna("").astype(str).str.contains(q, case=False, regex=False)
            explorer_df = explorer_df[mask]

    display_df = explorer_df.drop(columns=["_source_file"], errors="ignore")

    meta_left, meta_right = st.columns([3, 1])
    with meta_left:
        st.caption(f"Showing **{len(display_df):,}** matching title{'s' if len(display_df) != 1 else ''}.")
    with meta_right:
        if not display_df.empty:
            csv_bytes = display_df.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Export Filtered CSV",
                data=csv_bytes,
                file_name="streamscope_filtered.csv",
                mime="text/csv",
                width="stretch",
            )

    if not display_df.empty:
        st.dataframe(display_df, width="stretch", hide_index=True, height=520)
    else:
        render_empty_state("No titles match the current filters.", "Try clearing the search query or filters.")


# ---------------------------------------------------------------------------
# CONTENT ANALYSIS
# ---------------------------------------------------------------------------
elif page == "Content Analysis":
    st.markdown('<div class="hero-eyebrow">Catalog Analysis</div>', unsafe_allow_html=True)
    st.title("Content Analysis")
    st.caption("Deep dive into genres, producing countries, ratings, release trends, and runtime/seasons.")

    top_n = int(st.session_state["top_n_categories"])
    tab_genres, tab_ratings, tab_timeline, tab_kdrama = st.tabs(
        ["Genres & Countries", "Ratings, Scores & Duration", "Release Trends", "K-Dramas"]
    )

    with tab_genres:
        left, right = st.columns(2)
        with left:
            if genre_column and not filtered_data.empty:
                genre_data = (
                    explode_csv_column(filtered_data[genre_column])
                    .value_counts()
                    .head(top_n)
                    .reset_index(name="count")
                )
                genre_data = genre_data.rename(columns={genre_data.columns[0]: "genre"})
                fig = px.bar(
                    genre_data,
                    x="count",
                    y="genre",
                    orientation="h",
                    labels={"genre": "", "count": "Titles"},
                    color_discrete_sequence=["#B44CFF"],
                )
                fig = apply_chart_layout(fig, title=f"Top {top_n} Genres", height=420, show_legend=False)
                fig.update_yaxes(autorange="reversed")
                fig.update_traces(
                    marker_line_width=0,
                    hovertemplate="<b>%{y}</b><br>%{x:,} titles<extra></extra>",
                )
                st.plotly_chart(fig, width="stretch")
            else:
                render_empty_state("No genre column detected.")

        with right:
            if country_column and not filtered_data.empty:
                country_counts = (
                    explode_csv_column(filtered_data[country_column])
                    .value_counts()
                    .head(top_n)
                    .reset_index(name="count")
                )
                country_counts = country_counts.rename(columns={country_counts.columns[0]: "country"})
                fig = px.bar(
                    country_counts,
                    x="count",
                    y="country",
                    orientation="h",
                    labels={"country": "", "count": "Titles"},
                    color_discrete_sequence=["#E50914"],
                )
                fig = apply_chart_layout(fig, title=f"Top {top_n} Countries", height=420, show_legend=False)
                fig.update_yaxes(autorange="reversed")
                fig.update_traces(
                    marker_line_width=0,
                    hovertemplate="<b>%{y}</b><br>%{x:,} titles<extra></extra>",
                )
                st.plotly_chart(fig, width="stretch")
            else:
                render_empty_state("No country column detected.")

    with tab_ratings:
        r_left, r_right = st.columns(2)
        with r_left:
            if rating_column and not filtered_data.empty:
                rating_counts = (
                    filtered_data[rating_column]
                    .dropna()
                    .astype(str)
                    .value_counts()
                    .head(top_n)
                    .reset_index(name="count")
                )
                rating_counts = rating_counts.rename(columns={rating_counts.columns[0]: "rating"})
                fig = px.bar(
                    rating_counts,
                    x="rating",
                    y="count",
                    labels={"rating": "Rating", "count": "Titles"},
                    color_discrete_sequence=["#2F80ED"],
                )
                fig = apply_chart_layout(fig, title="Distribution by Maturity Rating", height=390, show_legend=False)
                fig.update_traces(hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>")
                st.plotly_chart(fig, width="stretch")
            else:
                render_empty_state("No rating column detected.")

        with r_right:
            if duration_column and not filtered_data.empty:
                movie_mins = parse_minutes(filtered_data[duration_column])
                tv_seasons = parse_seasons(filtered_data[duration_column])
                if not movie_mins.empty:
                    fig = px.histogram(
                        movie_mins,
                        nbins=30,
                        labels={"value": "Duration (minutes)", "count": "Movies"},
                        color_discrete_sequence=["#1CE783"],
                    )
                    fig = apply_chart_layout(
                        fig,
                        title=f"Movie Runtime Distribution (median {movie_mins.median():.0f} min)",
                        height=390,
                        show_legend=False,
                    )
                    fig.update_traces(hovertemplate="%{x} min<br>%{y:,} movies<extra></extra>")
                    st.plotly_chart(fig, width="stretch")
                elif not tv_seasons.empty:
                    s_counts = tv_seasons.astype(int).value_counts().sort_index().reset_index(name="count")
                    s_counts = s_counts.rename(columns={s_counts.columns[0]: "seasons"})
                    fig = px.bar(s_counts, x="seasons", y="count", color_discrete_sequence=["#1CE783"])
                    fig = apply_chart_layout(fig, title="TV Show Seasons Distribution", height=390, show_legend=False)
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No parseable duration values found.")
            else:
                render_empty_state("No duration column detected.")

        if score_column and not filtered_data.empty:
            valid_scores = pd.to_numeric(filtered_data[score_column], errors="coerce").dropna()
            if not valid_scores.empty:
                st.markdown("---")
                s_left, s_right = st.columns([1.15, 1])
                with s_left:
                    fig = px.histogram(
                        valid_scores,
                        nbins=24,
                        labels={"value": "User Score (0–10)", "count": "Titles"},
                        color_discrete_sequence=["#F5C518"],
                    )
                    fig = apply_chart_layout(
                        fig,
                        title=f"Score Distribution ({len(valid_scores):,} rated · avg {valid_scores.mean():.2f})",
                        height=360,
                        show_legend=False,
                    )
                    fig.update_traces(hovertemplate="Score %{x}<br>%{y:,} titles<extra></extra>")
                    st.plotly_chart(fig, width="stretch")
                with s_right:
                    show_cols = [c for c in (title_column, platform_column, year_column, score_column) if c]
                    top_rated = (
                        filtered_data[filtered_data[score_column].notna()][show_cols]
                        .sort_values(score_column, ascending=False)
                        .head(10)
                    )
                    st.markdown("**Top Rated Titles (Real Scores)**")
                    st.dataframe(top_rated, width="stretch", hide_index=True, height=318)

    with tab_timeline:
        if year_column and type_column and not filtered_data.empty:
            t_df = filtered_data[[year_column, type_column]].copy()
            t_df["year"] = pd.to_numeric(t_df[year_column], errors="coerce")
            t_df = t_df.dropna(subset=["year"])
            t_df["year"] = t_df["year"].astype(int)
            t_df["content_type"] = t_df[type_column].fillna("Unknown").astype(str)
            grouped = t_df.groupby(["year", "content_type"]).size().reset_index(name="count")
            fig = px.line(
                grouped,
                x="year",
                y="count",
                color="content_type",
                labels={"year": "Release Year", "count": "Titles", "content_type": "Format"},
                color_discrete_sequence=["#E50914", "#B44CFF", "#2F80ED"],
            )
            fig = apply_chart_layout(fig, title="Release Volume Over Time by Format", height=420, show_legend=True)
            fig.update_traces(line={"width": 2.5}, hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>")
            st.plotly_chart(fig, width="stretch")
        elif year_column and not filtered_data.empty:
            year_counts = (
                pd.to_numeric(filtered_data[year_column], errors="coerce")
                .dropna()
                .astype(int)
                .value_counts()
                .sort_index()
                .reset_index(name="count")
            )
            year_counts = year_counts.rename(columns={year_counts.columns[0]: "year"})
            fig = px.bar(year_counts, x="year", y="count", color_discrete_sequence=["#E50914"])
            fig = apply_chart_layout(fig, title="Release Volume Over Time", height=420, show_legend=False)
            st.plotly_chart(fig, width="stretch")
        else:
            render_empty_state("Release-year column is required for timeline analysis.")

    with tab_kdrama:
        kdrama_df = (
            data[data[platform_column].astype(str) == "K-Drama"].copy()
            if platform_column
            else pd.DataFrame()
        )
        if kdrama_df.empty:
            render_empty_state(
                "No K-Drama dataset loaded.",
                "Place kdrama.csv or KdramadatasetMDL.csv in StreamScope/data/ or upload it in the sidebar.",
            )
        else:
            raw_k_count = len(kdrama_df)
            if title_column and title_column in kdrama_df.columns:
                # Prefer richer MDL rows when a title appears in both K-Drama CSVs
                kdrama_df["_is_mdl"] = kdrama_df["_source_file"].astype(str).str.lower().str.contains("mdl").astype(int)
                kdrama_df["_norm_title"] = kdrama_df[title_column].astype(str).str.strip().str.lower()
                kdrama_df = (
                    kdrama_df.sort_values("_is_mdl", ascending=False)
                    .drop_duplicates(subset=["_norm_title"], keep="first")
                    .drop(columns=["_is_mdl", "_norm_title"], errors="ignore")
                )

            k_avg_score = (
                f"{kdrama_df[score_column].dropna().mean():.2f} / 10"
                if score_column and not kdrama_df[score_column].dropna().empty
                else "—"
            )
            k_years = (
                pd.to_numeric(kdrama_df[year_column], errors="coerce").dropna()
                if year_column
                else pd.Series(dtype=float)
            )
            k_span = f"{int(k_years.min())}–{int(k_years.max())}" if not k_years.empty else "—"
            k_networks_series = (
                explode_csv_column(kdrama_df["original_network"])
                if "original_network" in kdrama_df.columns
                else pd.Series(dtype=str)
            )
            k_top_net = str(k_networks_series.value_counts().index[0]) if not k_networks_series.empty else "—"
            k_top_net_cnt = int(k_networks_series.value_counts().iloc[0]) if not k_networks_series.empty else 0

            k_sub = (
                f"Deduplicated from {raw_k_count:,} rows"
                if raw_k_count != len(kdrama_df)
                else "Unique K-Drama titles"
            )
            render_kpi_grid(
                [
                    ("K-Dramas", f"{len(kdrama_df):,}", k_sub),
                    ("Average Score", k_avg_score, "Real user ratings"),
                    ("Top Network", k_top_net, f"{k_top_net_cnt:,} series"),
                    ("Release Span", k_span, "Year of release"),
                ],
                compact=bool(st.session_state["compact_metrics"]),
            )

            k_left, k_right = st.columns(2)
            with k_left:
                if not k_networks_series.empty:
                    net_counts = (
                        k_networks_series.value_counts()
                        .head(top_n)
                        .reset_index(name="count")
                    )
                    net_counts = net_counts.rename(columns={net_counts.columns[0]: "network"})
                    fig = px.bar(
                        net_counts,
                        x="count",
                        y="network",
                        orientation="h",
                        labels={"network": "", "count": "K-Dramas"},
                        color_discrete_sequence=["#FF6B8B"],
                    )
                    fig = apply_chart_layout(
                        fig,
                        title="K-Dramas by Original Network",
                        height=380,
                        show_legend=False,
                    )
                    fig.update_yaxes(autorange="reversed")
                    fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} dramas<extra></extra>")
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No original network column found.")

            with k_right:
                if not k_years.empty:
                    ky_counts = (
                        k_years.astype(int)
                        .value_counts()
                        .sort_index()
                        .reset_index(name="count")
                    )
                    ky_counts = ky_counts.rename(columns={ky_counts.columns[0]: "year"})
                    fig = px.area(
                        ky_counts,
                        x="year",
                        y="count",
                        labels={"year": "Release Year", "count": "K-Dramas"},
                    )
                    fig = apply_chart_layout(
                        fig,
                        title="K-Dramas Released by Year",
                        height=380,
                        show_legend=False,
                    )
                    fig.update_traces(
                        line={"color": "#FF6B8B", "width": 2.5},
                        fill="tozeroy",
                        fillgradient={
                            "type": "vertical",
                            "colorscale": [
                                [0.0, "rgba(255, 107, 139, 0.03)"],
                                [1.0, "rgba(255, 107, 139, 0.34)"],
                            ],
                        },
                        hovertemplate="<b>%{x}</b><br>%{y:,} dramas<extra></extra>",
                    )
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No release-year values found.")

            kb_left, kb_right = st.columns([1, 1.2])
            with kb_left:
                if genre_column and genre_column in kdrama_df.columns:
                    kg = (
                        explode_csv_column(kdrama_df[genre_column])
                        .value_counts()
                        .head(top_n)
                        .reset_index(name="count")
                    )
                    kg = kg.rename(columns={kg.columns[0]: "genre"})
                    fig = px.bar(
                        kg,
                        x="count",
                        y="genre",
                        orientation="h",
                        labels={"genre": "", "count": "K-Dramas"},
                        color_discrete_sequence=["#B44CFF"],
                    )
                    fig = apply_chart_layout(
                        fig,
                        title="Top K-Drama Genres",
                        height=360,
                        show_legend=False,
                    )
                    fig.update_yaxes(autorange="reversed")
                    fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} dramas<extra></extra>")
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No genre column found.")

            with kb_right:
                k_cols = [
                    c
                    for c in (title_column, "original_network", year_column, "episodes", score_column)
                    if c and c in kdrama_df.columns
                ]
                if k_cols and score_column and score_column in kdrama_df.columns:
                    top_kdramas = (
                        kdrama_df[kdrama_df[score_column].notna()][k_cols]
                        .sort_values(score_column, ascending=False)
                        .head(12)
                    )
                    st.markdown("**Highest-Rated K-Dramas**")
                    st.dataframe(top_kdramas, width="stretch", hide_index=True, height=320)

            if "watch_platforms" in kdrama_df.columns:
                wp_series = explode_csv_column(kdrama_df["watch_platforms"])
                if not wp_series.empty:
                    wp_counts = wp_series.value_counts().head(top_n).reset_index(name="count")
                    wp_counts = wp_counts.rename(columns={wp_counts.columns[0]: "platform"})
                    fig = px.bar(
                        wp_counts,
                        x="count",
                        y="platform",
                        orientation="h",
                        labels={"platform": "", "count": "K-Dramas"},
                        color_discrete_sequence=["#00A8E1"],
                    )
                    fig = apply_chart_layout(
                        fig,
                        title="Where to Watch K-Dramas (Streaming Platforms)",
                        height=360,
                        show_legend=False,
                    )
                    fig.update_yaxes(autorange="reversed")
                    fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} dramas<extra></extra>")
                    st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# PLATFORM COMPARISON
# ---------------------------------------------------------------------------
elif page == "Platform Comparison":
    st.markdown('<div class="hero-eyebrow">Market Comparison</div>', unsafe_allow_html=True)
    st.title("Compare Streaming Platforms")
    st.caption("Compare catalog scale and content mix across all loaded real datasets.")

    unique_platforms = (
        sorted(data[platform_column].dropna().astype(str).unique().tolist())
        if platform_column
        else []
    )
    if len(unique_platforms) <= 1:
        st.info(
            f"Currently only **{unique_platforms[0] if unique_platforms else 'one dataset'}** is loaded. "
            "Upload another platform's CSV in the sidebar (or add it to `StreamScope/data/`) "
            "to enable true multi-platform comparisons — no synthetic platform data is generated."
        )

    if platform_column and type_column and not filtered_data.empty:
        comparison = (
            filtered_data[[platform_column, type_column]]
            .fillna("Unknown")
            .astype(str)
            .groupby([platform_column, type_column])
            .size()
            .reset_index(name="count")
        )
        fig = px.bar(
            comparison,
            x=platform_column,
            y="count",
            color=type_column,
            barmode="group",
            labels={platform_column: "Platform", "count": "Titles", type_column: "Type"},
            color_discrete_sequence=["#E50914", "#B44CFF", "#2F80ED", "#1CE783"],
        )
        fig = apply_chart_layout(fig, title="Platform-wise Content Mix", height=400, show_legend=True)
        fig.update_traces(hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>")
        st.plotly_chart(fig, width="stretch")

        if year_column and len(unique_platforms) > 1:
            trend_df = data[[platform_column, year_column]].copy()
            trend_df["year"] = pd.to_numeric(trend_df[year_column], errors="coerce")
            trend_df = trend_df.dropna(subset=["year"])
            trend_df["year"] = trend_df["year"].astype(int)
            trend_grouped = (
                trend_df.groupby([platform_column, "year"]).size().reset_index(name="count")
            )
            fig2 = px.line(
                trend_grouped,
                x="year",
                y="count",
                color=platform_column,
                labels={"year": "Release Year", "count": "Titles", platform_column: "Platform"},
                color_discrete_sequence=FALLBACK_PALETTE,
            )
            fig2 = apply_chart_layout(fig2, title="Release Year Growth by Platform", height=380, show_legend=True)
            st.plotly_chart(fig2, width="stretch")
    else:
        render_empty_state("Platform and content-type columns are required for comparison.")


# ---------------------------------------------------------------------------
# INSIGHTS
# ---------------------------------------------------------------------------
elif page == "Insights":
    st.markdown('<div class="hero-eyebrow">Streaming Signals</div>', unsafe_allow_html=True)
    st.title("Data Insights")
    st.caption("Metrics and data-quality signals computed directly from your loaded CSV.")

    total = len(filtered_data)
    insight_cards: list[tuple[str, str, str]] = []

    if type_column and total:
        type_mix = filtered_data[type_column].dropna().astype(str).value_counts()
        if not type_mix.empty:
            top_type = str(type_mix.index[0])
            top_cnt = int(type_mix.iloc[0])
            insight_cards.append(("Leading Format", top_type, f"{top_cnt:,} titles ({top_cnt / total * 100:.1f}%)"))

    if genre_column and total:
        g_counts = explode_csv_column(filtered_data[genre_column]).value_counts()
        if not g_counts.empty:
            insight_cards.append(("Top Genre", str(g_counts.index[0]), f"{int(g_counts.iloc[0]):,} tagged titles"))

    if country_column and total:
        c_counts = explode_csv_column(filtered_data[country_column]).value_counts()
        if not c_counts.empty:
            insight_cards.append(("Top Country", str(c_counts.index[0]), f"{int(c_counts.iloc[0]):,} titles"))

    if year_column and total:
        y_counts = pd.to_numeric(filtered_data[year_column], errors="coerce").dropna().astype(int).value_counts()
        if not y_counts.empty:
            insight_cards.append(("Peak Release Year", str(y_counts.index[0]), f"{int(y_counts.iloc[0]):,} titles released"))

    if score_column and total:
        valid_scores = pd.to_numeric(filtered_data[score_column], errors="coerce").dropna()
        if not valid_scores.empty:
            insight_cards.append(("Average Score", f"{valid_scores.mean():.2f} / 10", f"Across {len(valid_scores):,} rated titles"))

    if insight_cards:
        render_kpi_grid(insight_cards, compact=bool(st.session_state["compact_metrics"]))

    section_heading("Data Completeness", "Non-null coverage for every column in the selected dataset.")
    clean_df = filtered_data.drop(columns=["_source_file"], errors="ignore")
    if not clean_df.empty:
        completeness = pd.DataFrame(
            {
                "Column": clean_df.columns,
                "Non-Null Rows": [int(clean_df[c].notna().sum()) for c in clean_df.columns],
                "Missing Rows": [int(clean_df[c].isna().sum()) for c in clean_df.columns],
                "Completeness (%)": [round(float(clean_df[c].notna().mean() * 100), 1) for c in clean_df.columns],
            }
        ).sort_values("Completeness (%)", ascending=True)
        st.dataframe(
            completeness,
            width="stretch",
            hide_index=True,
            column_config={
                "Completeness (%)": st.column_config.ProgressColumn(
                    "Completeness (%)",
                    min_value=0,
                    max_value=100,
                    format="%.1f%%",
                )
            },
        )
    else:
        render_empty_state("No rows available for completeness analysis.")


# ---------------------------------------------------------------------------
# SETTINGS
# ---------------------------------------------------------------------------
elif page == "Settings":
    st.markdown('<div class="hero-eyebrow">Workspace</div>', unsafe_allow_html=True)
    st.title("Settings")
    st.caption("Customize dashboard display preferences and inspect loaded dataset files.")

    col_pref, col_src = st.columns([1, 1.35])
    with col_pref:
        st.subheader("Display Preferences")
        st.session_state["compact_metrics"] = st.toggle(
            "Compact KPI cards",
            value=bool(st.session_state["compact_metrics"]),
        )
        st.session_state["show_release_insights"] = st.toggle(
            "Show release-year chart on Overview",
            value=bool(st.session_state["show_release_insights"]),
            help="When turned off, Overview displays the Top Genres chart instead.",
        )
        st.session_state["show_chart_grid"] = st.toggle(
            "Show subtle chart gridlines",
            value=bool(st.session_state["show_chart_grid"]),
        )
        st.session_state["top_n_categories"] = st.slider(
            "Top categories in Content Analysis",
            min_value=5,
            max_value=25,
            value=int(st.session_state["top_n_categories"]),
        )

    with col_src:
        st.subheader("Loaded Data Sources")
        if data_sources:
            st.dataframe(pd.DataFrame(data_sources), width="stretch", hide_index=True)
        else:
            render_empty_state("No CSV files loaded.")
        st.caption(
            "To compare multiple streaming services, add real CSV files into `StreamScope/data/` "
            "or upload multiple CSVs in the sidebar."
        )

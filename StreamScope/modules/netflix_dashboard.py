from __future__ import annotations

import html
import re
from typing import Callable

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


NETFLIX_RED = "#E50914"
NETFLIX_ACCENTS = ["#E50914", "#B81D24", "#FF4B55", "#B44CFF", "#6B7280"]
MONTH_ORDER = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _explode_values(series: pd.Series) -> pd.Series:
    """Split comma-separated values cleanly and drop blanks/NaN."""
    cleaned = series.dropna().astype(str).str.split(",").explode().str.strip()
    return cleaned[(cleaned != "") & (cleaned.str.lower() != "nan")]


def _parse_movie_minutes(df: pd.DataFrame) -> pd.Series:
    """Extract numeric duration in minutes strictly from Movie rows."""
    if "duration" not in df.columns or "type" not in df.columns:
        return pd.Series(dtype=float)
    movies = df[df["type"] == "Movie"]["duration"].dropna().astype(str)
    mins = movies.str.extract(r"(\d+)\s*min", flags=re.IGNORECASE)[0]
    return pd.to_numeric(mins, errors="coerce").dropna()


def _parse_tv_seasons(df: pd.DataFrame) -> pd.Series:
    """Extract integer season counts strictly from TV Show rows."""
    if "duration" not in df.columns or "type" not in df.columns:
        return pd.Series(dtype=int)
    shows = df[df["type"] == "TV Show"]["duration"].dropna().astype(str)
    seasons = shows.str.extract(r"(\d+)\s*season", flags=re.IGNORECASE)[0]
    return pd.to_numeric(seasons, errors="coerce").dropna().astype(int)


def _reset_netflix_filters(min_yr: int, max_yr: int) -> None:
    st.session_state["nf_filter_type"] = "All"
    st.session_state["nf_filter_years"] = (min_yr, max_yr)
    st.session_state["nf_filter_country"] = "All Countries"
    st.session_state["nf_filter_genre"] = "All Genres"
    st.session_state["nf_filter_rating"] = "All Ratings"


def render_netflix_dashboard(
    netflix_df: pd.DataFrame,
    logo_uri: str,
    render_html: Callable[[str], None],
    render_kpi_grid: Callable[[list[tuple[str, str, str]], bool], None],
    section_heading: Callable[[str, str], None],
    render_empty_state: Callable[[str, str], None],
    apply_chart_layout: Callable[..., go.Figure],
    compact_metrics: bool = False,
) -> None:
    """Render the complete Netflix Intelligence analytics dashboard using real data only."""
    if netflix_df.empty:
        render_empty_state("No Netflix records found.", "Check that netflix_titles.csv is loaded.")
        return

    # Ensure strictly Netflix rows only
    base = netflix_df.copy()
    if "platform" in base.columns:
        base = base[base["platform"].astype(str) == "Netflix"].copy()

    rating_col = "maturity_rating" if "maturity_rating" in base.columns else ("rating" if "rating" in base.columns else None)
    genre_col = "listed_in" if "listed_in" in base.columns else ("genre" if "genre" in base.columns else None)
    country_col = "country" if "country" in base.columns else None
    year_col = "release_year" if "release_year" in base.columns else None
    date_added_col = "date_added" if "date_added" in base.columns else None

    # Hero header with Netflix logo
    render_html(
        f"""
<section class="hero hero--compact platform-hero" style="border-color:rgba(229,9,20,0.35);">
<div class="platform-hero-row">
<img class="platform-hero-logo" src="{logo_uri}" alt="Netflix logo" />
<div>
<div class="hero-eyebrow" style="margin-bottom:0.35rem;">NETFLIX INTELLIGENCE</div>
<h1 style="font-size:clamp(2rem,3.4vw,3.1rem);margin-bottom:0.45rem;">Inside the World of Netflix</h1>
<p class="hero-subtitle">Explore Netflix's content catalogue through data, trends and insights.</p>
</div>
</div>
</section>
"""
    )

    # -----------------------------------------------------------------------
    # 5. Interactive Filters
    # -----------------------------------------------------------------------
    all_years = (
        pd.to_numeric(base[year_col], errors="coerce").dropna().astype(int)
        if year_col
        else pd.Series(dtype=int)
    )
    min_yr = int(all_years.min()) if not all_years.empty else 1925
    max_yr = int(all_years.max()) if not all_years.empty else 2021

    country_opts = (
        ["All Countries", *sorted(_explode_values(base[country_col]).unique().tolist())]
        if country_col
        else ["All Countries"]
    )
    genre_opts = (
        ["All Genres", *sorted(_explode_values(base[genre_col]).unique().tolist())]
        if genre_col
        else ["All Genres"]
    )
    rating_opts = (
        ["All Ratings", *sorted(base[rating_col].dropna().astype(str).unique().tolist()), "Not Rated / Missing"]
        if rating_col
        else ["All Ratings"]
    )

    if "nf_filter_type" not in st.session_state:
        _reset_netflix_filters(min_yr, max_yr)

    with st.expander("Filter Netflix Catalogue", expanded=True):
        f1, f2, f3, f4, f5 = st.columns([1.0, 1.5, 1.2, 1.2, 1.0])
        with f1:
            sel_type = st.selectbox("Content Type", ["All", "Movie", "TV Show"], key="nf_filter_type")
        with f2:
            if min_yr < max_yr:
                sel_years = st.slider(
                    "Release Year Range",
                    min_value=min_yr,
                    max_value=max_yr,
                    key="nf_filter_years",
                )
            else:
                sel_years = (min_yr, max_yr)
        with f3:
            sel_country = st.selectbox("Country", country_opts, key="nf_filter_country")
        with f4:
            sel_genre = st.selectbox("Genre", genre_opts, key="nf_filter_genre")
        with f5:
            sel_rating = st.selectbox("Content Rating", rating_opts, key="nf_filter_rating")

        _, reset_col = st.columns([5, 1])
        with reset_col:
            st.button(
                "Reset Filters",
                key="nf_reset_btn",
                on_click=_reset_netflix_filters,
                args=(min_yr, max_yr),
                width="stretch",
            )

    # Apply filters strictly to Netflix DataFrame
    df = base.copy()
    if sel_type != "All" and "type" in df.columns:
        df = df[df["type"] == sel_type]
    if year_col and sel_years != (min_yr, max_yr):
        yr_num = pd.to_numeric(df[year_col], errors="coerce")
        df = df[(yr_num >= sel_years[0]) & (yr_num <= sel_years[1])]
    if sel_country != "All Countries" and country_col:
        c_pattern = rf"(?:^|,\s*){re.escape(sel_country)}(?:\s*,|$)"
        df = df[df[country_col].fillna("").astype(str).str.contains(c_pattern, regex=True)]
    if sel_genre != "All Genres" and genre_col:
        g_pattern = rf"(?:^|,\s*){re.escape(sel_genre)}(?:\s*,|$)"
        df = df[df[genre_col].fillna("").astype(str).str.contains(g_pattern, regex=True)]
    if sel_rating != "All Ratings" and rating_col:
        if sel_rating == "Not Rated / Missing":
            df = df[df[rating_col].isna()]
        else:
            df = df[df[rating_col].astype(str) == sel_rating]

    if df.empty:
        render_empty_state(
            "No Netflix titles match the selected filters.",
            "Click 'Reset Filters' above to restore the full Netflix catalogue.",
        )
        return

    # -----------------------------------------------------------------------
    # 2. Key Performance Indicators (6 Dynamic Cards)
    # -----------------------------------------------------------------------
    total_titles = len(df)
    movies_count = int((df["type"] == "Movie").sum()) if "type" in df.columns else 0
    tv_count = int((df["type"] == "TV Show").sum()) if "type" in df.columns else 0
    movie_pct = (movies_count / total_titles * 100.0) if total_titles else 0.0
    tv_pct = (tv_count / total_titles * 100.0) if total_titles else 0.0

    yr_valid = pd.to_numeric(df[year_col], errors="coerce").dropna() if year_col else pd.Series(dtype=float)
    avg_year = f"{yr_valid.mean():.0f}" if not yr_valid.empty else "—"
    yr_span = f"{int(yr_valid.min())}–{int(yr_valid.max())}" if not yr_valid.empty else "No year data"

    country_unique = int(_explode_values(df[country_col]).nunique()) if country_col else 0
    country_missing = int(df[country_col].isna().sum()) if country_col else 0
    genre_unique = int(_explode_values(df[genre_col]).nunique()) if genre_col else 0

    render_kpi_grid(
        [
            ("Total Netflix Titles", f"{total_titles:,}", f"of {len(base):,} total records"),
            ("Total Movies", f"{movies_count:,}", f"{movie_pct:.1f}% of filtered titles"),
            ("Total TV Shows", f"{tv_count:,}", f"{tv_pct:.1f}% of filtered titles"),
        ],
        compact=compact_metrics,
    )
    render_kpi_grid(
        [
            ("Average Release Year", avg_year, f"Span: {yr_span}"),
            ("Number of Countries", f"{country_unique:,}", f"{country_missing:,} rows unspecified" if country_missing else "All rows tagged"),
            ("Number of Genres", f"{genre_unique:,}", "Distinct listed categories"),
        ],
        compact=compact_metrics,
    )

    # -----------------------------------------------------------------------
    # 3. Content Distribution Analysis
    # -----------------------------------------------------------------------
    section_heading(
        "Content Distribution Analysis",
        "Format mix, top genres, maturity ratings, release timeline, and producing countries.",
    )

    # Row 1: Movies vs TV Donut + Top 10 Genres
    c1, c2 = st.columns([1, 1.35])
    with c1:
        if "type" in df.columns:
            t_counts = df["type"].fillna("Unknown").astype(str).value_counts().reset_index(name="count")
            t_counts = t_counts.rename(columns={t_counts.columns[0]: "content_type"})
            fig = px.pie(
                t_counts,
                names="content_type",
                values="count",
                hole=0.70,
                color="content_type",
                color_discrete_map={"Movie": NETFLIX_RED, "TV Show": "#B44CFF", "Unknown": "#6B7280"},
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
                x=0.5, y=0.5, showarrow=False,
                font={"family": "Space Grotesk, sans-serif", "size": 20, "color": "#F5F5F7"},
            )
            st.plotly_chart(fig, width="stretch")

    with c2:
        if genre_col:
            g_counts = _explode_values(df[genre_col]).value_counts().head(10).reset_index(name="count")
            g_counts = g_counts.rename(columns={g_counts.columns[0]: "genre"})
            fig = px.bar(
                g_counts,
                x="count",
                y="genre",
                orientation="h",
                labels={"genre": "", "count": "Listed Title Occurrences"},
                color_discrete_sequence=[NETFLIX_RED],
            )
            fig = apply_chart_layout(fig, title="Top 10 Genres (Multi-Genre Split)", height=360, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} titles<extra></extra>")
            st.plotly_chart(fig, width="stretch")

    # Row 2: Content Ratings + Release Year Line Chart
    r1, r2 = st.columns([1, 1.35])
    with r1:
        if rating_col:
            rat_counts = (
                df[rating_col]
                .fillna("Not Rated / Missing")
                .astype(str)
                .value_counts()
                .head(12)
                .reset_index(name="count")
            )
            rat_counts = rat_counts.rename(columns={rat_counts.columns[0]: "rating"})
            fig = px.bar(
                rat_counts,
                x="rating",
                y="count",
                labels={"rating": "Rating", "count": "Titles"},
                color_discrete_sequence=["#B81D24"],
            )
            fig = apply_chart_layout(fig, title="Content Rating Distribution", height=360, show_legend=False)
            fig.update_traces(hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>")
            st.plotly_chart(fig, width="stretch")
        else:
            render_empty_state("No rating column available.")

    with r2:
        if not yr_valid.empty:
            y_counts = yr_valid.astype(int).value_counts().sort_index().reset_index(name="count")
            y_counts = y_counts.rename(columns={y_counts.columns[0]: "year"})
            fig = px.line(
                y_counts,
                x="year",
                y="count",
                labels={"year": "Original Release Year", "count": "Titles"},
            )
            fig = apply_chart_layout(fig, title="Titles by Original Release Year", height=360, show_legend=False)
            fig.update_traces(
                line={"color": NETFLIX_RED, "width": 2.5},
                fill="tozeroy",
                fillgradient={
                    "type": "vertical",
                    "colorscale": [[0.0, "rgba(229,9,20,0.02)"], [1.0, "rgba(229,9,20,0.28)"]],
                },
                hovertemplate="<b>%{x}</b><br>%{y:,} titles<extra></extra>",
            )
            st.plotly_chart(fig, width="stretch")

    # Row 3: Country-wise distribution (full width for readability)
    if country_col:
        c_counts = _explode_values(df[country_col]).value_counts().head(10).reset_index(name="count")
        c_counts = c_counts.rename(columns={c_counts.columns[0]: "country"})
        if not c_counts.empty:
            fig = px.bar(
                c_counts,
                x="count",
                y="country",
                orientation="h",
                labels={"country": "", "count": "Titles"},
                color_discrete_sequence=["#FF4B55"],
            )
            fig = apply_chart_layout(fig, title="Top 10 Content-Producing Countries (Multi-Country Split)", height=360, show_legend=False)
            fig.update_yaxes(autorange="reversed")
            fig.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,} titles<extra></extra>")
            st.plotly_chart(fig, width="stretch")

    # -----------------------------------------------------------------------
    # 4. Advanced Content Analysis
    # -----------------------------------------------------------------------
    section_heading(
        "Advanced Content Analysis",
        "Duration, season depth, catalogue addition dates, directors, and cast.",
    )

    adv_tab_dur, adv_tab_added, adv_tab_people = st.tabs(
        ["Duration & Seasons", "Catalogue Addition Trends", "Directors & Cast"]
    )

    with adv_tab_dur:
        d_left, d_right = st.columns(2)
        with d_left:
            movie_mins = _parse_movie_minutes(df)
            if not movie_mins.empty:
                avg_min = float(movie_mins.mean())
                med_min = float(movie_mins.median())
                bins = pd.cut(movie_mins, bins=range(0, int(movie_mins.max()) + 20, 15))
                top_bin = bins.value_counts().index[0]
                fig = px.histogram(
                    movie_mins,
                    nbins=28,
                    labels={"value": "Duration (minutes)", "count": "Movies"},
                    color_discrete_sequence=[NETFLIX_RED],
                )
                fig = apply_chart_layout(
                    fig,
                    title=f"Movie Duration Histogram (avg {avg_min:.0f} min · median {med_min:.0f} min)",
                    height=370,
                    show_legend=False,
                )
                fig.update_traces(hovertemplate="%{x} min<br>%{y:,} movies<extra></extra>")
                st.plotly_chart(fig, width="stretch")
                st.caption(f"Most common duration range: **{int(top_bin.left)}–{int(top_bin.right)} min** ({len(movie_mins):,} movies with parsed duration).")
            else:
                render_empty_state("No Movie duration records in the current filter.")

        with d_right:
            tv_seasons = _parse_tv_seasons(df)
            if not tv_seasons.empty:
                s_counts = tv_seasons.value_counts().sort_index().reset_index(name="count")
                s_counts = s_counts.rename(columns={s_counts.columns[0]: "seasons"})
                most_common_s = int(tv_seasons.value_counts().index[0])
                fig = px.bar(
                    s_counts,
                    x="seasons",
                    y="count",
                    labels={"seasons": "Number of Seasons", "count": "TV Shows"},
                    color_discrete_sequence=["#B44CFF"],
                )
                fig = apply_chart_layout(
                    fig,
                    title=f"TV Show Season Distribution (mode: {most_common_s} season{'s' if most_common_s != 1 else ''})",
                    height=370,
                    show_legend=False,
                )
                fig.update_traces(hovertemplate="<b>%{x} season(s)</b><br>%{y:,} TV shows<extra></extra>")
                st.plotly_chart(fig, width="stretch")
                st.caption(f"Most common season count: **{most_common_s} season{'s' if most_common_s != 1 else ''}** ({int(tv_seasons.value_counts().iloc[0]):,} shows).")
            else:
                render_empty_state("No TV Show season records in the current filter.")

    with adv_tab_added:
        if date_added_col:
            parsed_dates = pd.to_datetime(df[date_added_col].astype(str).str.strip(), errors="coerce")
            valid_dates = parsed_dates.dropna()
            missing_dates = int(parsed_dates.isna().sum())
            if not valid_dates.empty:
                st.caption(
                    f"Showing **when titles were added to Netflix** (`date_added`), not their original release year. "
                    f"({missing_dates:,} rows missing `date_added`.)"
                )
                a_left, a_right = st.columns(2)
                with a_left:
                    add_yr = valid_dates.dt.year.value_counts().sort_index().reset_index(name="count")
                    add_yr = add_yr.rename(columns={add_yr.columns[0]: "year"})
                    fig = px.bar(
                        add_yr, x="year", y="count",
                        labels={"year": "Year Added to Netflix", "count": "Titles Added"},
                        color_discrete_sequence=[NETFLIX_RED],
                    )
                    fig = apply_chart_layout(fig, title="Titles Added to Netflix by Year", height=360, show_legend=False)
                    st.plotly_chart(fig, width="stretch")

                with a_right:
                    add_mo = (
                        valid_dates.dt.month_name()
                        .value_counts()
                        .reindex(MONTH_ORDER, fill_value=0)
                        .reset_index()
                    )
                    add_mo.columns = ["month", "count"]
                    fig = px.bar(
                        add_mo, x="month", y="count",
                        labels={"month": "Month Added", "count": "Titles Added"},
                        color_discrete_sequence=["#B44CFF"],
                    )
                    fig = apply_chart_layout(fig, title="Monthly Catalogue Additions", height=360, show_legend=False)
                    st.plotly_chart(fig, width="stretch")
            else:
                render_empty_state("No valid date_added values in the current filter.")
        else:
            render_empty_state("No date_added column available.")

    with adv_tab_people:
        p_left, p_right = st.columns(2)
        with p_left:
            if "director" in df.columns:
                dir_counts = _explode_values(df["director"]).value_counts().head(10).reset_index(name="count")
                dir_counts = dir_counts.rename(columns={dir_counts.columns[0]: "director"})
                if not dir_counts.empty:
                    fig = px.bar(
                        dir_counts, x="count", y="director", orientation="h",
                        labels={"director": "", "count": "Listed Titles"},
                        color_discrete_sequence=[NETFLIX_RED],
                    )
                    fig = apply_chart_layout(fig, title="Top 10 Directors (Excluding Missing)", height=380, show_legend=False)
                    fig.update_yaxes(autorange="reversed")
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No director records available.")
        with p_right:
            if "cast" in df.columns:
                cast_counts = _explode_values(df["cast"]).value_counts().head(10).reset_index(name="count")
                cast_counts = cast_counts.rename(columns={cast_counts.columns[0]: "actor"})
                if not cast_counts.empty:
                    fig = px.bar(
                        cast_counts, x="count", y="actor", orientation="h",
                        labels={"actor": "", "count": "Listed Appearances"},
                        color_discrete_sequence=["#B44CFF"],
                    )
                    fig = apply_chart_layout(fig, title="Top 10 Cast Members (Excluding Missing)", height=380, show_legend=False)
                    fig.update_yaxes(autorange="reversed")
                    st.plotly_chart(fig, width="stretch")
                else:
                    render_empty_state("No cast records available.")

    # -----------------------------------------------------------------------
    # 6. Automatic Data Insights ("What the Data Reveals")
    # -----------------------------------------------------------------------
    section_heading("What the Data Reveals", "Key observations computed directly from your filtered Netflix dataset.")
    insights: list[str] = []
    if total_titles:
        insights.append(f"**Movies** account for **{movie_pct:.1f}%** ({movies_count:,}) and **TV Shows** for **{tv_pct:.1f}%** ({tv_count:,}) of the filtered catalogue.")
    if genre_col:
        top_g = _explode_values(df[genre_col]).value_counts()
        if not top_g.empty:
            insights.append(f"The most frequently listed genre tag is **{top_g.index[0]}** ({int(top_g.iloc[0]):,} occurrences; multi-genre titles contribute to each listed genre).")
    if country_col:
        top_c = _explode_values(df[country_col]).value_counts()
        if not top_c.empty:
            insights.append(f"The leading content-producing country is **{top_c.index[0]}** ({int(top_c.iloc[0]):,} listed titles; {int(df[country_col].isna().sum()):,} rows have no country specified).")
    if not yr_valid.empty:
        peak_y = yr_valid.astype(int).value_counts()
        insights.append(f"The most represented original release year is **{int(peak_y.index[0])}** with **{int(peak_y.iloc[0]):,} titles**.")
    if rating_col:
        top_r = df[rating_col].dropna().astype(str).value_counts()
        if not top_r.empty:
            insights.append(f"The most frequent content rating is **{top_r.index[0]}** ({int(top_r.iloc[0]):,} titles).")
    mm = _parse_movie_minutes(df)
    if not mm.empty:
        insights.append(f"The average movie duration is **{mm.mean():.1f} minutes** (median: **{mm.median():.0f} minutes**).")

    insights_html = "".join(
        f'<li style="margin:0.4rem 0;color:#D5DAE6;">'
        f'{re.sub(r"\*\*(.*?)\*\*", r"<strong style=\"color:#FFFFFF\">\1</strong>", html.escape(line))}'
        f'</li>'
        for line in insights
    )
    render_html(
        f'<div class="kpi-card" style="padding:1.35rem 1.6rem;"><ul style="margin:0;padding-left:1.2rem;line-height:1.6;">{insights_html}</ul></div>'
    )
    st.caption("Data note: Catalogue count does not equal viewership or popularity, and original release year differs from the date a title was added to Netflix.")

    # -----------------------------------------------------------------------
    # 7. Netflix Content Explorer
    # -----------------------------------------------------------------------
    section_heading("Netflix Content Explorer", "Search, sort, paginate, and export filtered Netflix records.")
    ex1, ex2, ex3, ex4 = st.columns([2.2, 1.1, 1.0, 1.1])
    with ex1:
        search_title = st.text_input("Search by title", placeholder="e.g. Stranger Things, Dark, Crown...", key="nf_search")
    with ex2:
        sort_by = st.selectbox("Sort by", ["Release Year (Newest)", "Release Year (Oldest)", "Title (A–Z)"], key="nf_sort")
    with ex3:
        page_size = st.selectbox("Rows per page", [25, 50, 100], key="nf_page_size")
    with ex4:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        display_cols = [
            c for c in ("title", "type", "director", "cast", "country", "date_added", "release_year", rating_col, "duration", genre_col)
            if c and c in df.columns
        ]
        export_df = df[display_cols].copy()
        st.download_button(
            "Download CSV",
            data=export_df.to_csv(index=False).encode("utf-8"),
            file_name="netflix_filtered.csv",
            mime="text/csv",
            width="stretch",
            key="nf_download_csv",
        )

    table_df = export_df.copy()
    if search_title.strip() and "title" in table_df.columns:
        table_df = table_df[table_df["title"].fillna("").astype(str).str.contains(search_title.strip(), case=False, regex=False)]

    if sort_by == "Release Year (Newest)" and "release_year" in table_df.columns:
        table_df = table_df.sort_values("release_year", ascending=False, na_position="last")
    elif sort_by == "Release Year (Oldest)" and "release_year" in table_df.columns:
        table_df = table_df.sort_values("release_year", ascending=True, na_position="last")
    elif sort_by == "Title (A–Z)" and "title" in table_df.columns:
        table_df = table_df.sort_values("title", ascending=True, na_position="last")

    total_pages = max(1, (len(table_df) + int(page_size) - 1) // int(page_size))
    p_col1, p_col2 = st.columns([3, 1])
    with p_col1:
        st.caption(f"Showing **{len(table_df):,}** Netflix title{'s' if len(table_df) != 1 else ''} (Page 1–{total_pages}).")
    with p_col2:
        current_page = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1, key="nf_page_num", label_visibility="collapsed")

    start_idx = (int(current_page) - 1) * int(page_size)
    end_idx = start_idx + int(page_size)
    st.dataframe(table_df.iloc[start_idx:end_idx], width="stretch", hide_index=True, height=460)

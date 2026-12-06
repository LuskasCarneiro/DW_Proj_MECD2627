"""Generate a high-resolution Star / Constellation Schema PNG diagram from the F1 DW design."""

from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, ConnectionPatch


OUTPUT_PATH = Path(__file__).resolve().parent / "star_schema.png"


# Table definitions matching sql/schema.sql exactly
TABLES = {
    # --- Conformed Dimensions (Top Row) ---
    "dim_date": {
        "title": "dim_date",
        "subtitle": "Temporal • Conformed",
        "kind": "conformed",
        "cols": [
            ("PK", "date_key", "INTEGER"),
            ("", "full_date", "DATE"),
            ("", "year", "INTEGER"),
            ("", "quarter", "INTEGER"),
            ("", "month / month_name", "INT / VARCHAR"),
            ("", "day / day_of_week", "INTEGER"),
            ("", "day_name / is_weekend", "VARCHAR / BOOL"),
        ],
    },
    "dim_driver": {
        "title": "dim_driver",
        "subtitle": "Conformed • SCD Type 2",
        "kind": "scd2",
        "cols": [
            ("PK", "driver_key", "INTEGER"),
            ("NK", "driver_id", "VARCHAR"),
            ("", "abbreviation", "VARCHAR"),
            ("SCD", "driver_number", "VARCHAR"),
            ("", "full_name / nationality", "VARCHAR"),
            ("SCD", "team_name", "VARCHAR"),
            ("", "valid_from / valid_to", "DATE"),
            ("", "is_current", "BOOLEAN"),
        ],
    },
    "dim_team": {
        "title": "dim_team",
        "subtitle": "Conformed • SCD Type 2",
        "kind": "scd2",
        "cols": [
            ("PK", "team_key", "INTEGER"),
            ("NK", "team_id", "VARCHAR"),
            ("SCD", "team_name", "VARCHAR"),
            ("", "team_color", "VARCHAR"),
            ("", "valid_from", "DATE"),
            ("", "valid_to", "DATE"),
            ("", "is_current", "BOOLEAN"),
        ],
    },
    "dim_circuit": {
        "title": "dim_circuit",
        "subtitle": "Conformed",
        "kind": "conformed",
        "cols": [
            ("PK", "circuit_key", "INTEGER"),
            ("NK", "circuit_natural_key", "VARCHAR"),
            ("", "event_name", "VARCHAR"),
            ("", "official_event_name", "VARCHAR"),
            ("", "location", "VARCHAR"),
            ("", "country", "VARCHAR"),
            ("", "event_format", "VARCHAR"),
        ],
    },
    "dim_session": {
        "title": "dim_session",
        "subtitle": "Conformed",
        "kind": "conformed",
        "cols": [
            ("PK", "session_key", "INTEGER"),
            ("NK", "session_code", "VARCHAR"),
            ("", "session_name", "VARCHAR"),
            ("", "session_category", "VARCHAR"),
            ("", "awards_points", "BOOLEAN"),
        ],
    },
    # --- Fact Tables (Middle Row) ---
    "fact_lap": {
        "title": "fact_lap",
        "subtitle": "Transaction Fact • Grain: 1 Driver × 1 Lap × 1 Session",
        "kind": "fact",
        "cols": [
            ("PK", "lap_fact_key", "BIGINT"),
            ("FK", "date_key → dim_date", "INTEGER"),
            ("FK", "driver_key → dim_driver", "INTEGER"),
            ("FK", "team_key → dim_team", "INTEGER"),
            ("FK", "circuit_key → dim_circuit", "INTEGER"),
            ("FK", "session_key → dim_session", "INTEGER"),
            ("FK", "compound_key → dim_compound", "INTEGER"),
            ("FK", "track_status_key → dim_track_status", "INTEGER"),
            ("FK", "weather_key → dim_weather", "INTEGER"),
            ("DD", "season / round_number / lap_number / stint", "INTEGER"),
            ("ADD", "lap_time_sec / sector1..3_time_sec", "DOUBLE"),
            ("ADD", "pit_duration_sec / lap_count / is_pit_lap", "DBL / INT"),
            ("CTX", "tyre_life / is_fresh_tyre / is_accurate", "INT / BOOL"),
            ("CTX", "speed_i1 / speed_i2 / speed_st", "DOUBLE"),
            ("CTX", "air_temp_c / track_temp_c", "DOUBLE"),
        ],
    },
    "fact_championship_snapshot": {
        "title": "fact_championship_snapshot",
        "subtitle": "Periodic Snapshot Fact • Grain: 1 Driver × 1 GP Round",
        "kind": "fact",
        "cols": [
            ("PK", "snapshot_fact_key", "BIGINT"),
            ("FK", "date_key → dim_date", "INTEGER"),
            ("FK", "driver_key → dim_driver", "INTEGER"),
            ("FK", "team_key → dim_team", "INTEGER"),
            ("FK", "circuit_key → dim_circuit", "INTEGER"),
            ("FK", "session_key → dim_session", "INTEGER"),
            ("FK", "finish_status_key → dim_finish_status", "INTEGER"),
            ("DD", "season / round_number", "INTEGER"),
            ("SEMI", "cumulative_points", "DOUBLE"),
            ("SEMI", "cumulative_wins", "INTEGER"),
            ("SEMI", "points_gap_to_leader", "DOUBLE"),
            ("ADD", "race_points / sprint_points / round_points", "DOUBLE"),
            ("ADD", "races_started", "INTEGER"),
            ("CTX", "grid_pos / finish_pos / champ_pos / gained", "INTEGER"),
        ],
    },
    # --- Fact-Specific Dimensions (Bottom Row) ---
    "dim_compound": {
        "title": "dim_compound",
        "subtitle": "fact_lap Dimension",
        "kind": "dim",
        "cols": [
            ("PK", "compound_key", "INTEGER"),
            ("NK", "compound_code", "VARCHAR"),
            ("", "compound_category", "VARCHAR"),
        ],
    },
    "dim_track_status": {
        "title": "dim_track_status",
        "subtitle": "fact_lap Dimension",
        "kind": "dim",
        "cols": [
            ("PK", "track_status_key", "INTEGER"),
            ("NK", "status_code", "VARCHAR"),
            ("", "status_name", "VARCHAR"),
            ("", "is_neutralized", "BOOLEAN"),
        ],
    },
    "dim_weather": {
        "title": "dim_weather",
        "subtitle": "fact_lap Dimension",
        "kind": "dim",
        "cols": [
            ("PK", "weather_key", "INTEGER"),
            ("NK", "weather_natural_key", "VARCHAR"),
            ("", "is_raining / rain_label", "BOOL / VARCHAR"),
            ("", "track_temp_band", "VARCHAR"),
            ("", "air_temp_band", "VARCHAR"),
            ("", "wind_band", "VARCHAR"),
        ],
    },
    "dim_finish_status": {
        "title": "dim_finish_status",
        "subtitle": "fact_championship_snapshot Dim",
        "kind": "dim_snap",
        "cols": [
            ("PK", "finish_status_key", "INTEGER"),
            ("NK", "status_text", "VARCHAR"),
            ("", "status_category", "VARCHAR"),
            ("", "is_finished", "BOOLEAN"),
        ],
    },
}

PALETTE = {
    "fact": {"header": "#1B365D", "body": "#F4F7FB", "border": "#1B365D"},
    "conformed": {"header": "#0F766E", "body": "#F0FDFA", "border": "#0F766E"},
    "scd2": {"header": "#B45309", "body": "#FFFBEB", "border": "#B45309"},
    "dim": {"header": "#4338CA", "body": "#EEF2FF", "border": "#4338CA"},
    "dim_snap": {"header": "#9D174D", "body": "#FDF2F8", "border": "#9D174D"},
}

BADGE_COLORS = {
    "PK": ("#1E293B", "#FFFFFF"),
    "FK": ("#DBEAFE", "#1E40AF"),
    "NK": ("#E2E8F0", "#334155"),
    "SCD": ("#FEF3C7", "#92400E"),
    "DD": ("#E0E7FF", "#3730A3"),
    "ADD": ("#DCFCE7", "#166534"),
    "SEMI": ("#FCE7F3", "#9D174D"),
    "CTX": ("#F1F5F9", "#475569"),
}


def draw_table(ax, x, y_top, width, spec):
    """Draw a clean ERD table box and return its bounding box (x, y_bottom, width, height)."""
    colors = PALETTE[spec["kind"]]
    header_h = 0.68
    row_h = 0.30
    pad_bottom = 0.14
    total_h = header_h + len(spec["cols"]) * row_h + pad_bottom
    y_bottom = y_top - total_h

    # Outer card
    card = FancyBboxPatch(
        (x, y_bottom),
        width,
        total_h,
        boxstyle="round,pad=0.02,rounding_size=0.10",
        facecolor=colors["body"],
        edgecolor=colors["border"],
        linewidth=1.8,
        zorder=3,
    )
    ax.add_patch(card)

    # Header bar
    header = FancyBboxPatch(
        (x, y_top - header_h),
        width,
        header_h,
        boxstyle="round,pad=0.02,rounding_size=0.10",
        facecolor=colors["header"],
        edgecolor=colors["border"],
        linewidth=1.5,
        zorder=4,
    )
    ax.add_patch(header)

    # Title & subtitle
    ax.text(
        x + 0.14,
        y_top - 0.25,
        spec["title"],
        fontsize=11,
        fontweight="bold",
        color="#FFFFFF",
        va="center",
        ha="left",
        family="DejaVu Sans",
        zorder=5,
    )
    ax.text(
        x + 0.14,
        y_top - 0.52,
        spec["subtitle"],
        fontsize=7.6,
        color="#E2E8F0",
        va="center",
        ha="left",
        family="DejaVu Sans",
        zorder=5,
    )

    # Rows
    for idx, (tag, col_name, dtype) in enumerate(spec["cols"]):
        ry = y_top - header_h - (idx + 0.55) * row_h
        if idx > 0:
            ax.plot(
                [x + 0.06, x + width - 0.06],
                [ry + row_h * 0.48, ry + row_h * 0.48],
                color="#CBD5E1",
                linewidth=0.5,
                zorder=4,
            )

        if tag:
            bg, fg = BADGE_COLORS.get(tag, ("#E2E8F0", "#334155"))
            badge = FancyBboxPatch(
                (x + 0.10, ry - 0.095),
                0.56,
                0.19,
                boxstyle="round,pad=0.01,rounding_size=0.04",
                facecolor=bg,
                edgecolor="none",
                zorder=5,
            )
            ax.add_patch(badge)
            ax.text(
                x + 0.38,
                ry,
                tag,
                fontsize=6.4,
                fontweight="bold",
                color=fg,
                va="center",
                ha="center",
                family="DejaVu Sans Mono",
                zorder=6,
            )

        ax.text(
            x + 0.76,
            ry,
            col_name,
            fontsize=8.0,
            fontweight="bold" if tag in ("PK", "SEMI", "ADD") else "normal",
            color="#0F172A",
            va="center",
            ha="left",
            family="DejaVu Sans",
            zorder=5,
        )
        ax.text(
            x + width - 0.10,
            ry,
            dtype,
            fontsize=7.2,
            color="#64748B",
            va="center",
            ha="right",
            family="DejaVu Sans Mono",
            zorder=5,
        )

    return (x, y_bottom, width, total_h)


def connect_boxes(ax, p1, p2, color="#64748B", rad=0.0, lw=1.4, ls="-"):
    """Draw a clean curved/straight relationship line between two points."""
    ax.annotate(
        "",
        xy=p2,
        xytext=p1,
        arrowprops=dict(
            arrowstyle="-|>",
            color=color,
            lw=lw,
            ls=ls,
            connectionstyle=f"arc3,rad={rad}",
            shrinkA=2,
            shrinkB=2,
        ),
        zorder=2,
    )


def main():
    fig, ax = plt.subplots(figsize=(23, 14.5), dpi=200)
    ax.set_xlim(0, 23)
    ax.set_ylim(0, 14.5)
    ax.axis("off")
    fig.patch.set_facecolor("#FFFFFF")

    # Title Banner
    ax.text(
        11.5,
        14.08,
        "Formula 1 Data Warehouse — Dimensional Star / Constellation Schema (DuckDB)",
        fontsize=17,
        fontweight="bold",
        color="#0F172A",
        ha="center",
        va="center",
        family="DejaVu Sans",
    )
    ax.text(
        11.5,
        13.68,
        "MECD Data Warehouses (FEUP)  •  Seasons 2024–2026 (OpenF1 + Jolpica-F1)  •  9 Dimensions (2 SCD Type 2) & 2 Fact Tables",
        fontsize=10,
        color="#475569",
        ha="center",
        va="center",
        family="DejaVu Sans",
    )

    boxes = {}

    # --- Top Row: 5 Conformed Dimensions ---
    top_y = 13.25
    top_specs = [
        ("dim_date", 0.45, 4.15),
        ("dim_driver", 4.90, 4.35),
        ("dim_team", 9.55, 3.85),
        ("dim_circuit", 13.70, 4.35),
        ("dim_session", 18.35, 4.20),
    ]
    for name, x, w in top_specs:
        boxes[name] = draw_table(ax, x, top_y, w, TABLES[name])

    # --- Middle Row: 2 Fact Tables ---
    mid_y = 9.25
    boxes["fact_lap"] = draw_table(ax, 2.35, mid_y, 7.60, TABLES["fact_lap"])
    boxes["fact_championship_snapshot"] = draw_table(
        ax, 12.65, mid_y, 7.80, TABLES["fact_championship_snapshot"]
    )

    # --- Bottom Row: Fact-Specific Dimensions ---
    bot_y = 3.35
    boxes["dim_compound"] = draw_table(ax, 0.55, bot_y, 4.15, TABLES["dim_compound"])
    boxes["dim_track_status"] = draw_table(ax, 5.10, bot_y, 4.35, TABLES["dim_track_status"])
    boxes["dim_weather"] = draw_table(ax, 9.85, bot_y, 4.65, TABLES["dim_weather"])
    boxes["dim_finish_status"] = draw_table(ax, 16.55, bot_y, 4.95, TABLES["dim_finish_status"])

    # Helper anchors
    def bot_mid(name, offset_x=0.0):
        x, yb, w, _ = boxes[name]
        return (x + w / 2 + offset_x, yb)

    def top_mid(name, offset_x=0.0):
        x, yb, w, h = boxes[name]
        return (x + w / 2 + offset_x, yb + h)

    # Connect Top Conformed Dimensions -> BOTH Fact Tables
    conformed_targets_lap = [
        ("dim_date", -2.8, 0.06),
        ("dim_driver", -1.4, 0.03),
        ("dim_team", 0.0, 0.0),
        ("dim_circuit", 1.4, -0.05),
        ("dim_session", 2.8, -0.07),
    ]
    for dname, lap_off, rad in conformed_targets_lap:
        col = PALETTE[TABLES[dname]["kind"]]["border"]
        connect_boxes(ax, bot_mid(dname, -0.25), top_mid("fact_lap", lap_off), color=col, rad=rad, lw=1.35)

    conformed_targets_snap = [
        ("dim_date", -2.8, 0.07),
        ("dim_driver", -1.4, 0.05),
        ("dim_team", 0.0, 0.0),
        ("dim_circuit", 1.4, -0.03),
        ("dim_session", 2.8, -0.06),
    ]
    for dname, snap_off, rad in conformed_targets_snap:
        col = PALETTE[TABLES[dname]["kind"]]["border"]
        connect_boxes(
            ax,
            bot_mid(dname, 0.25),
            top_mid("fact_championship_snapshot", snap_off),
            color=col,
            rad=rad,
            lw=1.35,
            ls="--",
        )

    # Connect Bottom Fact-Specific Dimensions -> Fact Tables
    connect_boxes(ax, top_mid("dim_compound"), bot_mid("fact_lap", -2.1), color="#4338CA", rad=-0.05, lw=1.5)
    connect_boxes(ax, top_mid("dim_track_status"), bot_mid("fact_lap", 0.0), color="#4338CA", rad=0.0, lw=1.5)
    connect_boxes(ax, top_mid("dim_weather"), bot_mid("fact_lap", 2.1), color="#4338CA", rad=0.06, lw=1.5)
    connect_boxes(
        ax,
        top_mid("dim_finish_status"),
        bot_mid("fact_championship_snapshot", 0.8),
        color="#9D174D",
        rad=0.04,
        lw=1.5,
    )

    # Legend bar at bottom (two clean non-overlapping rows)
    legend_items = [
        ("Fact Table", "#1B365D"),
        ("Conformed Dimension", "#0F766E"),
        ("SCD Type 2 Dimension", "#B45309"),
        ("fact_lap Dimension", "#4338CA"),
        ("Snapshot Dimension", "#9D174D"),
    ]
    lx = 3.25
    for label, color in legend_items:
        swatch = FancyBboxPatch(
            (lx, 0.44),
            0.28,
            0.22,
            boxstyle="round,pad=0.01,rounding_size=0.04",
            facecolor=color,
            edgecolor="none",
            zorder=5,
        )
        ax.add_patch(swatch)
        ax.text(
            lx + 0.36,
            0.55,
            label,
            fontsize=8.8,
            fontweight="bold",
            color="#334155",
            va="center",
            ha="left",
            family="DejaVu Sans",
        )
        lx += 3.35

    ax.text(
        11.5,
        0.16,
        "Tags:  PK = Surrogate Primary Key  |  FK = Foreign Key (1→*)  |  NK = Natural Key  |  DD = Degenerate Dim  |  ADD = Additive  |  SEMI = Semi-Additive  |  SCD = Tracked by SCD2  |  Solid/Dashed lines = FKs to fact_lap / fact_championship_snapshot",
        fontsize=8.0,
        color="#475569",
        va="center",
        ha="center",
        family="DejaVu Sans",
    )

    plt.tight_layout(pad=0.2)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_PATH, dpi=200, bbox_inches="tight", facecolor="#FFFFFF")
    plt.close(fig)
    print(f"Saved diagram to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

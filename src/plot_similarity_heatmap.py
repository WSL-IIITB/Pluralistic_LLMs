#!/usr/bin/env python3
"""
Generic Cross-Lingual Semantic Similarity Heatmap Generator.

Generates a publication-quality 23x23 pairwise cosine similarity heatmap
for any query_id from data/analysis/similarity_<query_id>/matrix_native.csv,
grouping languages by linguistic family or script.

Usage:
    python3 src/plot_similarity_heatmap.py --query-id state_features
    python3 src/plot_similarity_heatmap.py --query-id self_dev_tips --space english
    python3 src/plot_similarity_heatmap.py --query-id self_image_life_goal --group-by scripts
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

# Configure matplotlib cache and non-interactive backend
os.environ["MPLCONFIGDIR"] = "/tmp/matplotlib"
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def plot_similarity_heatmap(
    query_id: str,
    space: str = "native",
    group_by: str = "families",
    output_path: Path = None,
) -> Path:
    matrix_filename = f"matrix_{space}.csv"
    csv_path = PROJECT_ROOT / "data" / "analysis" / f"similarity_{query_id}" / matrix_filename

    if not csv_path.exists():
        raise FileNotFoundError(
            f"Matrix file not found: {csv_path}. "
            f"Make sure you have run similarity analysis for query_id='{query_id}' first."
        )

    # Read CSV
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = list(csv.reader(f))

    headers = reader[0][1:]
    raw_matrix = np.array([[float(val) for val in row[1:]] for row in reader[1:]])

    # Load linguistic groups and languages config
    groups_cfg = json.loads(
        (PROJECT_ROOT / "config" / "language_groups.json").read_text(encoding="utf-8")
    )
    langs_cfg = json.loads(
        (PROJECT_ROOT / "config" / "languages.json").read_text(encoding="utf-8")
    )["languages"]
    name_map = {l["code"]: l["name"] for l in langs_cfg}
    name_map["en"] = "English"

    # Determine group mapping
    group_map = {}
    if group_by in groups_cfg:
        for grp_name, codes in groups_cfg[group_by].items():
            for c in codes:
                group_map[c] = grp_name
    group_map["en"] = "English"

    # Sort indices by group name, then language code
    sorted_indices = sorted(
        range(len(headers)),
        key=lambda i: (group_map.get(headers[i], "Unknown"), headers[i])
    )
    sorted_codes = [headers[i] for i in sorted_indices]
    sorted_matrix = raw_matrix[np.ix_(sorted_indices, sorted_indices)]

    # Dynamic vmin based on non-diagonal values to preserve contrast
    mask = ~np.eye(sorted_matrix.shape[0], dtype=bool)
    min_off_diag = float(np.min(sorted_matrix[mask])) if np.any(mask) else 0.0
    vmin = max(0.0, float(np.floor(min_off_diag * 10) / 10))

    # Plot
    fig, ax = plt.subplots(figsize=(11, 9), dpi=300)
    cax = ax.imshow(sorted_matrix, cmap="YlGnBu", vmin=vmin, vmax=1.0)

    # Axis ticks & labels
    ax.set_xticks(range(len(sorted_codes)))
    ax.set_yticks(range(len(sorted_codes)))

    x_labels = [f"{c} ({name_map.get(c, '')})" for c in sorted_codes]
    y_labels = [f"{c} [{group_map.get(c, '')[:5]}]" for c in sorted_codes]

    ax.set_xticklabels(x_labels, rotation=90, fontsize=8)
    ax.set_yticklabels(y_labels, fontsize=8)

    # Colorbar
    cbar = fig.colorbar(cax, ax=ax, fraction=0.046, pad=0.04)
    space_label = "Native Space (LaBSE)" if space == "native" else "English Space (MiniLM)"
    cbar.set_label(f"Cosine Similarity ({space_label})", fontsize=10)

    # Clean query title
    query_title = query_id.replace("_", " ").title()
    group_title = "Language Family" if group_by == "families" else "Script"
    ax.set_title(
        f"Cross-Lingual Pairwise Semantic Similarity\n"
        f"Query: \"{query_title}\" — Grouped by {group_title} ({space_label})",
        fontsize=12,
        pad=14,
        fontweight="bold"
    )

    plt.tight_layout()

    if output_path is None:
        out_dir = PROJECT_ROOT / "data" / "analysis" / f"similarity_{query_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"heatmap_similarity_{space}.png"

    plt.savefig(output_path, bbox_inches="tight")
    plt.close()

    print(f"Heatmap saved to: {output_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Generate a generic cross-lingual semantic similarity heatmap for any query."
    )
    parser.add_argument(
        "--query-id",
        required=True,
        help="Query identifier (e.g. state_features, self_dev_tips, self_image_life_goal)",
    )
    parser.add_argument(
        "--space",
        choices=["native", "english"],
        default="native",
        help="Vector space: 'native' (LaBSE) or 'english' (MiniLM). Default: native",
    )
    parser.add_argument(
        "--group-by",
        choices=["families", "scripts"],
        default="families",
        help="Grouping strategy for sorting: 'families' or 'scripts'. Default: families",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Custom output file path (.png). Defaults to data/analysis/similarity_<query_id>/heatmap_similarity_<space>.png",
    )

    args = parser.parse_args()
    plot_similarity_heatmap(
        query_id=args.query_id,
        space=args.space,
        group_by=args.group_by,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()

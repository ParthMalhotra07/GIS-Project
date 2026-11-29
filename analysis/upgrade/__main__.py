"""CLI for shared GIS releases and backend feature runners."""

import argparse
import json
from pathlib import Path

from .cooling import run_cooling
from .exposure import run_exposure
from .facility_exposure import run_facilities
from .growth_backtest import evaluate_growth, freeze_growth, prepare_growth
from .heat_backtest import evaluate_heat, freeze_heat, prepare_heat
from .optimization import run_optimization
from .matched_heat import run_matched
from .qa import run_qa
from .scenarios import run_scenarios
from .reference_review import run_reference_review
from .release import build_release, load_release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build-features")
    build.add_argument("--config", required=True, type=Path)
    build.add_argument("--output", required=True, type=Path)
    validate = commands.add_parser("validate-release")
    validate.add_argument("--release", required=True, type=Path)
    qa = commands.add_parser("run-qa")
    qa.add_argument("--release", required=True, type=Path)
    qa.add_argument("--config", required=True, type=Path)
    qa.add_argument("--output", required=True, type=Path)
    exposure = commands.add_parser("run-exposure")
    exposure.add_argument("--release", required=True, type=Path)
    exposure.add_argument("--population-manifest", required=True, type=Path)
    exposure.add_argument("--thermal-review", type=Path)
    exposure.add_argument("--config", required=True, type=Path)
    exposure.add_argument("--output", required=True, type=Path)
    facilities = commands.add_parser("run-facilities")
    facilities.add_argument("--release", required=True, type=Path)
    facilities.add_argument("--facility-manifest", required=True, type=Path)
    facilities.add_argument("--thermal-review", type=Path)
    facilities.add_argument("--config", required=True, type=Path)
    facilities.add_argument("--output", required=True, type=Path)
    optimization = commands.add_parser("run-optimization")
    optimization.add_argument("--release", required=True, type=Path)
    optimization.add_argument("--exposure", required=True, type=Path)
    optimization.add_argument("--suitability-manifest", required=True, type=Path)
    optimization.add_argument("--review", type=Path)
    optimization.add_argument("--config", required=True, type=Path)
    optimization.add_argument("--output", required=True, type=Path)
    cooling = commands.add_parser("run-cooling")
    cooling.add_argument("--release", required=True, type=Path)
    cooling.add_argument("--site-manifest", required=True, type=Path)
    cooling.add_argument("--review", type=Path)
    cooling.add_argument("--config", required=True, type=Path)
    cooling.add_argument("--output", required=True, type=Path)
    for task in ("heat", "growth"):
        prepare = commands.add_parser(f"prepare-{task}")
        prepare.add_argument("--release", required=True, type=Path)
        prepare.add_argument("--config", required=True, type=Path)
        prepare.add_argument("--review", type=Path)
        prepare.add_argument("--output", required=True, type=Path)
        freeze = commands.add_parser(f"freeze-{task}")
        freeze.add_argument("--training", required=True, type=Path)
        freeze.add_argument("--output", required=True, type=Path)
        evaluate = commands.add_parser(f"evaluate-{task}")
        evaluate.add_argument("--frozen", required=True, type=Path)
        evaluate.add_argument("--outcomes", required=True, type=Path)
        evaluate.add_argument("--output", required=True, type=Path)
    for name in ("run-matched", "run-scenarios"):
        command = commands.add_parser(name)
        command.add_argument("--release", required=True, type=Path)
        command.add_argument("--config", required=True, type=Path)
        command.add_argument("--output", required=True, type=Path)
        command.add_argument("--review", type=Path)
        command.add_argument("--thermal-review", type=Path)
        if name == "run-scenarios":
            command.add_argument("--auxiliary", required=True, type=Path)
    reference = commands.add_parser("review-classification")
    reference.add_argument("--release", required=True, type=Path)
    reference.add_argument("--audit", required=True, type=Path)
    reference.add_argument("--criteria", required=True, type=Path)
    reference.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build-features":
            build_release(args.config, args.output)
        elif args.command == "validate-release":
            manifest, *_ = load_release(args.release)
            print(json.dumps({key: manifest[key] for key in
                              ("release_id", "grid_id", "is_fixture", "validation_status", "row_counts")}))
        elif args.command == "run-qa":
            run_qa(args.release, args.config, args.output)
        elif args.command == "run-exposure":
            run_exposure(args.release, args.config, args.population_manifest, args.output, args.thermal_review)
        elif args.command == "run-facilities":
            run_facilities(args.release, args.facility_manifest, args.config, args.output, args.thermal_review)
        elif args.command == "run-optimization":
            run_optimization(args.release, args.exposure, args.suitability_manifest,
                             args.config, args.output, args.review)
        elif args.command == "run-cooling":
            run_cooling(args.release, args.site_manifest, args.config, args.output, args.review)
        elif args.command == "prepare-heat":
            prepare_heat(args.release, args.config, args.output, args.review)
        elif args.command == "freeze-heat":
            freeze_heat(args.training, args.output)
        elif args.command == "evaluate-heat":
            evaluate_heat(args.frozen, args.outcomes, args.output)
        elif args.command == "prepare-growth":
            prepare_growth(args.release, args.config, args.output, args.review)
        elif args.command == "freeze-growth":
            freeze_growth(args.training, args.output)
        elif args.command == "evaluate-growth":
            evaluate_growth(args.frozen, args.outcomes, args.output)
        elif args.command == "run-matched":
            run_matched(args.release, args.config, args.output, args.review, args.thermal_review)
        elif args.command == "review-classification":
            run_reference_review(args.release, args.audit, args.criteria, args.output)
        else:
            run_scenarios(args.release, args.config, args.auxiliary, args.output, args.review, args.thermal_review)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()

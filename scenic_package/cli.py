"""命令行接口 - 景区套餐组合工具主入口"""

import argparse
import sys
import os
from pathlib import Path

from .data_loader import (
    ScenicDataStore, load_scenario, load_comparison_config,
    DataLoadError, InvalidFileError
)
from .composer import PackageComposer
from .calculator import ProfitCalculator
from .comparator import StrategyComparator
from .report import ReportGenerator, PackageReport


EPILOG = """
使用示例:
  # 运行亲子两日游场景（样例数据）
  scenic-package --data-dir ./data --scenario ./data/scenarios/family_2days.json

  # 运行摄影一日游场景，输出JSON
  scenic-package -d ./data -s ./data/scenarios/photography_1day.json --format json -o result.json

  # 仅加载数据并查看概览
  scenic-package -d ./data --check-data

  # 运行所有内置样例场景
  scenic-package -d ./data --run-examples

  # 关闭彩色输出
  scenic-package -d ./data -s scenario.json --no-color

  # 经营策略对比(淡季促销 vs 旺季控量)，同一批数据在不同季节/库存/优惠力度下
  scenic-package -d ./data --compare ./data/scenarios/strategy_comparison.json
  scenic-package -d ./data --compare ./data/scenarios/strategy_comparison.json --format json -o cmp.json

数据文件说明:
  必需放在 --data-dir 指定目录下:
    tickets.json        门票数据
    cable_cars.json     索道数据
    shuttle_buses.json  摆渡车数据
    hotels.json         酒店数据
    restaurants.json    餐饮数据
    performances.json   演艺数据
    merchandise.json    文创商品数据
    coupons.json        优惠券数据
    inventory.json      库存数据(可选)
  场景文件可以放在任意位置，通过 --scenario 指定。
"""


def build_arg_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器"""
    parser = argparse.ArgumentParser(
        prog="scenic-package",
        description="⛰️  景区智能套餐组合推荐系统 - 从门票向吃住游购娱一体化经营",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EPILOG,
    )

    parser.add_argument(
        "-d", "--data-dir",
        type=str,
        default="./data",
        help="数据文件目录路径 (默认: ./data)",
    )

    parser.add_argument(
        "-s", "--scenario",
        type=str,
        help="场景配置JSON文件路径",
    )

    parser.add_argument(
        "-f", "--format",
        type=str,
        choices=["text", "json"],
        default="text",
        help="输出格式: text(可读文本) 或 json(机器可读) (默认: text)",
    )

    parser.add_argument(
        "-o", "--output",
        type=str,
        help="输出文件路径 (不指定则打印到终端)",
    )

    parser.add_argument(
        "--check-data",
        action="store_true",
        help="仅检查数据文件，加载后显示概览并退出",
    )

    parser.add_argument(
        "--run-examples",
        action="store_true",
        help="运行所有内置样例场景 (亲子/摄影/研学)",
    )

    parser.add_argument(
        "--no-color",
        action="store_true",
        help="关闭终端彩色输出",
    )

    parser.add_argument(
        "--compare",
        type=str,
        help="经营策略对比配置文件路径 (淡季促销 vs 旺季控量等策略对比)",
    )

    parser.add_argument(
        "--max-pkg",
        type=int,
        default=10,
        help="最大推荐套餐数量 (默认: 10)",
    )

    return parser


def _print_data_summary(data_dir: str, successes, errors, summary):
    """打印数据加载概览"""
    bold = "" if "--no-color" in sys.argv else "\033[1m"
    green = "" if "--no-color" in sys.argv else "\033[92m"
    red = "" if "--no-color" in sys.argv else "\033[91m"
    cyan = "" if "--no-color" in sys.argv else "\033[96m"
    reset = "" if "--no-color" in sys.argv else "\033[0m"
    yellow = "" if "--no-color" in sys.argv else "\033[93m"

    print(f"\n{bold}{'='*70}{reset}")
    print(f"{bold}  📂 数据加载报告{reset}")
    print(f"{bold}{'='*70}{reset}")
    print(f"  数据目录: {cyan}{data_dir}{reset}")

    print(f"\n{bold}  ✅ 成功加载 ({len(successes)}):{reset}")
    for f in successes:
        print(f"    {green}✓{reset} {f}")

    if errors:
        print(f"\n{red}  ❌ 加载失败 ({len(errors)}):{reset}")
        for e in errors:
            print(f"    {red}✗{reset} {e}")

    print(f"\n{bold}  📊 数据概览:{reset}")
    labels = {
        "tickets": "门票",
        "cable_cars": "索道",
        "shuttle_buses": "摆渡车",
        "hotels": "酒店",
        "restaurants": "餐饮",
        "performances": "演艺",
        "merchandise": "文创",
        "coupons": "优惠券",
        "inventory_items": "库存项",
    }
    for key, label in labels.items():
        count = summary.get(key, 0)
        color = green if count > 0 else yellow
        print(f"    {label:<6} : {color}{count:>4}{reset} 条记录")

    if errors:
        print(f"\n{red}⚠️  有部分数据文件未能加载，结果可能不完整！{reset}")
    print()


def _run_single_scenario(data_store: ScenicDataStore, scenario_path: str,
                         output_format: str, output_file: str,
                         no_color: bool, max_pkg: int) -> int:
    """运行单个场景"""
    red = "" if no_color else "\033[91m"
    green = "" if no_color else "\033[92m"
    yellow = "" if no_color else "\033[93m"
    reset = "" if no_color else "\033[0m"

    try:
        scenario = load_scenario(scenario_path)
    except InvalidFileError as e:
        print(f"{red}场景文件错误: {e}{reset}", file=sys.stderr)
        return 1
    except DataLoadError as e:
        print(f"{red}场景数据加载失败: {e}{reset}", file=sys.stderr)
        return 1

    composer = PackageComposer(data_store)
    try:
        valid_packages, invalid_packages = composer.compose(scenario)
    except ValueError as e:
        print(f"{red}套餐组合失败: {e}{reset}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"{red}套餐组合异常: {e}{reset}", file=sys.stderr)
        return 2

    calculator = ProfitCalculator(data_store)
    from .models import PackageValidationBreakdown

    validation_breakdowns = {}
    profit_comparisons = {}
    for pkg in valid_packages + invalid_packages:
        if not pkg.validation_breakdown:
            pkg.validation_breakdown = PackageValidationBreakdown()
        calculator.populate_revenue_dimension(pkg, scenario, pkg.validation_breakdown)
        validation_breakdowns[pkg.id] = pkg.validation_breakdown
        if pkg.profit_comparison:
            profit_comparisons[pkg.id] = pkg.profit_comparison

    benchmark = calculator.calculate_benchmark(scenario, valid_packages)
    inventory_impacts = calculator.calculate_inventory_impact(valid_packages, scenario)

    report = PackageReport(
        scenario=scenario,
        recommendations=valid_packages[:max_pkg],
        invalid_attempts=invalid_packages,
        inventory_impacts=inventory_impacts,
        benchmark=benchmark,
        validation_breakdowns=validation_breakdowns,
        profit_comparisons=profit_comparisons,
    )

    reporter = ReportGenerator(use_color=not no_color)
    if output_format == "json":
        content = reporter.render_json(report)
    else:
        content = reporter.render_text(report)

    if output_file:
        try:
            out_path = Path(output_file)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"{green}报告已保存到: {out_path.resolve()}{reset}")
        except OSError as e:
            print(f"{red}写入输出文件失败: {e}{reset}", file=sys.stderr)
            return 1
    else:
        print(content)

    return 0


def _run_examples(data_dir: str, no_color: bool) -> int:
    """运行所有内置样例场景"""
    scenario_dir = Path(data_dir) / "scenarios"
    examples = {
        "亲子两日游": "family_2days.json",
        "摄影一日游": "photography_1day.json",
        "研学团队游": "study_group.json",
    }

    ret = 0
    for name, filename in examples.items():
        path = scenario_dir / filename
        if not path.exists():
            print(f"\n⚠️  样例场景不存在: {path}")
            continue

        sep = "=" * 70
        print(f"\n\n{sep}")
        print(f"  ▶ 运行样例场景: {name}")
        print(f"  ▶ 文件: {path}")
        print(sep)

        data_store = ScenicDataStore(data_dir)
        successes, errors = data_store.load_all()

        r = _run_single_scenario(
            data_store=data_store,
            scenario_path=str(path),
            output_format="text",
            output_file="",
            no_color=no_color,
            max_pkg=5,
        )
        ret = max(ret, r)

    return ret


def _run_comparison(data_store: ScenicDataStore, config_path: str,
                    output_format: str, output_file: str,
                    no_color: bool) -> int:
    """运行经营策略对比"""
    red = "" if no_color else "\033[91m"
    green = "" if no_color else "\033[92m"
    reset = "" if no_color else "\033[0m"

    try:
        config = load_comparison_config(config_path)
    except InvalidFileError as e:
        print(f"{red}对比配置文件错误: {e}{reset}", file=sys.stderr)
        return 1
    except DataLoadError as e:
        print(f"{red}对比配置加载失败: {e}{reset}", file=sys.stderr)
        return 1

    comparator = StrategyComparator(data_store)
    try:
        comparison = comparator.compare(config)
    except ValueError as e:
        print(f"{red}策略对比失败: {e}{reset}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"{red}策略对比异常: {e}{reset}", file=sys.stderr)
        return 2

    reporter = ReportGenerator(use_color=not no_color)
    if output_format == "json":
        content = reporter.render_comparison_json(comparison)
    else:
        content = reporter.render_comparison_text(comparison)

    if output_file:
        try:
            out_path = Path(output_file)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"{green}对比报告已保存到: {out_path.resolve()}{reset}")
        except OSError as e:
            print(f"{red}写入输出文件失败: {e}{reset}", file=sys.stderr)
            return 1
    else:
        print(content)

    return 0


def main(argv=None) -> int:
    """主入口函数"""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    no_color = args.no_color
    red = "" if no_color else "\033[91m"
    yellow = "" if no_color else "\033[93m"
    green = "" if no_color else "\033[92m"
    reset = "" if no_color else "\033[0m"

    data_dir = os.path.abspath(args.data_dir)
    if not os.path.isdir(data_dir):
        print(f"{red}错误: 数据目录不存在: {data_dir}{reset}", file=sys.stderr)
        print(f"{yellow}提示: 使用 --data-dir 指定正确的数据目录路径{reset}", file=sys.stderr)
        return 1

    data_store = ScenicDataStore(data_dir)
    successes, errors = data_store.load_all()
    summary = data_store.summary()

    _print_data_summary(data_dir, successes, errors, summary)

    if args.check_data:
        has_required = summary.get("tickets", 0) > 0
        if has_required:
            print(f"{green}✅ 数据检查通过，门票数据已就绪{reset}")
            return 0
        else:
            print(f"{red}❌ 数据检查失败：缺少必需的门票数据{reset}", file=sys.stderr)
            return 1

    if args.run_examples:
        return _run_examples(data_dir, no_color)

    if args.compare:
        compare_path = os.path.abspath(args.compare)
        return _run_comparison(
            data_store=data_store,
            config_path=compare_path,
            output_format=args.format,
            output_file=args.output,
            no_color=no_color,
        )

    if not args.scenario:
        print(f"{red}错误: 请通过 --scenario 指定场景配置文件{reset}", file=sys.stderr)
        print(f"{yellow}提示: 使用 --help 查看帮助，或使用 --run-examples 运行内置样例{reset}", file=sys.stderr)
        return 1

    scenario_path = os.path.abspath(args.scenario)
    return _run_single_scenario(
        data_store=data_store,
        scenario_path=scenario_path,
        output_format=args.format,
        output_file=args.output,
        no_color=no_color,
        max_pkg=args.max_pkg,
    )


if __name__ == "__main__":
    sys.exit(main())

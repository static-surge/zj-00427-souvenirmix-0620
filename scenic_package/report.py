"""报告生成模块 - 格式化输出推荐套餐、不可组合原因、库存占用、收益对比"""

from typing import List
import json

from .models import (
    PackageReport, Package, PackageItem, ProductCategory,
    ValidationIssue, Scenario, Season, InventoryImpact,
    PackageValidationBreakdown, DimensionCheckResult,
    PackageProfitComparison, StrategyComparison, StrategyResult,
    TrafficImpact,
)


CATEGORY_ICONS = {
    ProductCategory.TICKET: "🎫",
    ProductCategory.CABLE_CAR: "🚡",
    ProductCategory.SHUTTLE_BUS: "🚌",
    ProductCategory.HOTEL: "🏨",
    ProductCategory.RESTAURANT: "🍽️",
    ProductCategory.PERFORMANCE: "🎭",
    ProductCategory.MERCHANDISE: "🎁",
    ProductCategory.COUPON: "🎟️",
}

SEASON_CN = {
    Season.PEAK: "旺季",
    Season.OFF_PEAK: "淡季",
    Season.FLAT: "平季",
}

DIMENSION_LABELS = {
    "inventory": "📦 库存占用",
    "time_slot": "⏰ 时段冲突",
    "duplicate_rights": "🔁 同类权益重复",
    "coupon_stacking": "🎟️ 优惠叠加",
    "revenue": "💰 收益对比",
}

DIMENSION_ORDER = ["inventory", "time_slot", "duplicate_rights", "coupon_stacking", "revenue"]

LEVEL_STYLES = {
    "error": "\033[91m",
    "warning": "\033[93m",
    "info": "\033[96m",
}
RESET = "\033[0m"
BOLD = "\033[1m"
HEADER = "\033[95m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"


def _c(text: str, style: str) -> str:
    return f"{style}{text}{RESET}"


class ReportGenerator:
    """报告生成器"""

    def __init__(self, use_color: bool = True):
        self.use_color = use_color
        if not use_color:
            global LEVEL_STYLES, RESET, BOLD, HEADER, GREEN, YELLOW, CYAN
            LEVEL_STYLES = {"error": "", "warning": "", "info": ""}
            RESET = ""
            BOLD = ""
            HEADER = ""
            GREEN = ""
            YELLOW = ""
            CYAN = ""

    def _bar(self, width: int = 70, char: str = "=") -> str:
        return _c(char * width, HEADER)

    def _section(self, title: str) -> str:
        return (
            f"\n{self._bar()}\n"
            f"{_c(f'  {title}', BOLD + HEADER)}\n"
            f"{self._bar(char='-')}\n"
        )

    def render_text(self, report: PackageReport) -> str:
        """生成纯文本格式报告"""
        lines = []
        lines.append(self._render_header(report))
        lines.append(self._render_scenario(report.scenario))
        lines.append(self._render_recommendations(report.recommendations))
        lines.append(self._render_invalid_packages(report.invalid_attempts))
        lines.append(self._render_inventory(report.inventory_impacts))
        lines.append(self._render_benchmark(report))
        lines.append(f"\n{self._bar()}")
        lines.append(f"{_c(f'报告生成时间: {report.timestamp}', CYAN)}")
        return "\n".join(lines)

    def _render_header(self, report: PackageReport) -> str:
        s = (
            f"\n{self._bar()}\n"
            f"{_c('  ⛰️  景区智能套餐组合推荐系统  ', BOLD + HEADER)}\n"
            f"{_c('  SCENIC AREA SMART PACKAGE BUNDLER  ', HEADER)}\n"
            f"{self._bar()}\n"
            f"{_c(f'场景: {report.scenario.name}', BOLD)}\n"
            f"{_c(f'描述: {report.scenario.description}', CYAN)}"
        )
        return s

    def _render_scenario(self, s: Scenario) -> str:
        lines = [self._section("📋 场景配置")]
        vp = s.visitor
        lines.append(f"  {_c('游客画像:', BOLD)} {vp.profile.value}")
        lines.append(f"  {_c('人员构成:', BOLD)} 成人{vp.adults}人 / 儿童{vp.children}人 / 老人{vp.seniors}人 (共计{vp.total_people}人)")
        lines.append(f"  {_c('停留天数:', BOLD)} {s.stay_days}天")
        lines.append(f"  {_c('预算范围:', BOLD)} {_c(f'¥{s.budget_min:,.0f}', GREEN)} ~ {_c(f'¥{s.budget_max:,.0f}', GREEN)}")
        lines.append(f"  {_c('出行季节:', BOLD)} {SEASON_CN.get(s.season, s.season.value)}")
        lines.append(f"  {_c('出行日期:', BOLD)} {s.date}")
        if s.preferred_tags:
            lines.append(f"  {_c('偏好标签:', BOLD)} {', '.join(s.preferred_tags)}")
        if s.excluded_tags:
            lines.append(f"  {_c('排除标签:', BOLD)} {', '.join(s.excluded_tags)}")
        return "\n".join(lines)

    def _render_recommendations(self, pkgs: List[Package]) -> str:
        lines = [self._section("⭐ 推荐套餐 (按综合评分排序)")]

        if not pkgs:
            lines.append(f"  {_c('⚠️  未找到符合所有约束的有效套餐，请考虑调整预算或放宽筛选条件', YELLOW)}")
            return "\n".join(lines)

        for idx, pkg in enumerate(pkgs, 1):
            lines.append(self._render_single_package(pkg, idx))
        return "\n".join(lines)

    def _render_validation_breakdown(self, pkg: Package) -> str:
        """渲染单个方案的五维校验面板"""
        lines = []
        breakdown = pkg.validation_breakdown
        if not breakdown:
            return ""

        lines.append(f"  {_c('🔍 五维约束核对:', BOLD)}")
        lines.append(f"  {'─' * 60}")

        dim_map = {
            "inventory": breakdown.inventory,
            "time_slot": breakdown.time_slot,
            "duplicate_rights": breakdown.duplicate_rights,
            "coupon_stacking": breakdown.coupon_stacking,
            "revenue": breakdown.revenue,
        }

        for dim_key in DIMENSION_ORDER:
            dim = dim_map[dim_key]
            label = DIMENSION_LABELS.get(dim_key, dim_key)

            if not dim.passed:
                status_icon = _c("✗", LEVEL_STYLES["error"])
                status_text = _c("未通过", LEVEL_STYLES["error"])
                style = LEVEL_STYLES.get(dim.level, "")
                lines.append(
                    f"    {status_icon} {label:<16} {status_text}  "
                    f"{_c(dim.message, style)}"
                )
                if dim.detail:
                    lines.append(f"        ↳ {_c(dim.detail, style)}")
                for issue in dim.issues:
                    if issue.level == "error":
                        issue_style = LEVEL_STYLES.get(issue.level, "")
                        lines.append(
                            f"        ↳ [{issue.code}] {_c(issue.message, issue_style)}"
                        )
                        if issue.detail:
                            lines.append(f"            {issue.detail}")
            elif dim.level == "warning":
                status_icon = _c("△", YELLOW)
                status_text = _c("有警告", YELLOW)
                lines.append(
                    f"    {status_icon} {label:<16} {status_text}  "
                    f"{_c(dim.message, YELLOW)}"
                )
                if dim.detail:
                    lines.append(f"        ↳ {_c(dim.detail, YELLOW)}")
                for issue in dim.issues:
                    if issue.level == "warning":
                        lines.append(
                            f"        ↳ [{issue.code}] {_c(issue.message, YELLOW)}"
                        )
                        if issue.detail:
                            lines.append(f"            {issue.detail}")
            else:
                status_icon = _c("✓", GREEN)
                status_text = _c("通过", GREEN)
                detail_str = f" — {dim.message}" if dim.message else ""
                lines.append(
                    f"    {status_icon} {label:<16} {status_text}{detail_str}"
                )

        if pkg.profit_comparison:
            pc = pkg.profit_comparison
            lines.append(f"  {'─' * 60}")
            lines.append(f"  {_c('📊 收益对比 (对比仅售门票):', BOLD)}")
            lines.append(
                f"    门票单卖: {_c(f'¥{pc.ticket_only_price:,.0f}', YELLOW)} "
                f"(毛利 {_c(f'¥{pc.ticket_only_profit:,.0f}', YELLOW)})  →  "
                f"套餐实付: {_c(f'¥{pc.package_price:,.0f}', GREEN)} "
                f"(毛利 {_c(f'¥{pc.package_profit:,.0f}', GREEN)})"
            )
            delta_color = GREEN if pc.profit_delta >= 0 else LEVEL_STYLES.get("error", "")
            lines.append(
                f"    客单价增量: {_c(f'+¥{pc.price_delta:+,.0f}', GREEN)}   "
                f"毛利增量: {_c(f'¥{pc.profit_delta:+,.0f}', delta_color)}   "
                f"连带销售率: {_c(f'{pc.upsell_rate*100:+.1f}%', GREEN)}"
            )
            verdict_color = GREEN if pc.profit_delta > 0 else (
                YELLOW if abs(pc.profit_delta) < 0.01 else LEVEL_STYLES.get("error", ""))
            lines.append(f"    结论: {_c(pc.verdict, BOLD + verdict_color)}")
            if pc.detail:
                lines.append(f"    说明: {pc.detail}")

        return "\n".join(lines)

    def _render_single_package(self, pkg: Package, idx: int) -> str:
        lines = []
        star = "⭐" * min(5, max(1, int(pkg.score / 50)))
        lines.append(f"\n  {_c(f'【方案 {idx}】 {star}  综合评分: {pkg.score:.1f}', BOLD + GREEN)}")
        lines.append(f"  {'─' * 60}")

        lines.append(f"  {_c('📦 套餐明细:', BOLD)}")
        for i, item in enumerate(pkg.items, 1):
            icon = CATEGORY_ICONS.get(item.product.category, "📌")
            cat_name = item.product.category.value
            has_breakdown = (item.adult_qty > 0 or item.child_qty > 0 or item.senior_qty > 0) and (
                item.adult_qty + item.child_qty + item.senior_qty == item.quantity
                and not (item.adult_qty == item.quantity and item.child_qty == 0 and item.senior_qty == 0)
            )
            if has_breakdown:
                qty_str = f" [{item.quantity_breakdown}]"
            elif item.quantity > 1:
                qty_str = f" x{item.quantity}"
            else:
                qty_str = ""

            coupon_str = ""
            if item.applied_coupon:
                c = item.applied_coupon
                if c.discount_type == "amount":
                    coupon_str = f" {_c(f'[使用{c.name} -¥{c.discount_value:.0f}]', YELLOW)}"
                else:
                    coupon_str = f" {_c(f'[使用{c.name} -{c.discount_value*100:.0f}%]', YELLOW)}"

            lines.append(
                f"    {i:2d}. {icon} {item.product.name:<30} "
                f"{_c(cat_name, CYAN):<12} "
                f"¥{item.product.price:>7.0f}{qty_str:<18} "
                f"= {_c(f'¥{item.discounted_price:>8.0f}', GREEN)}{coupon_str}"
            )

        lines.append(f"  {'─' * 60}")
        lines.append(f"  {_c('💰 经济指标:', BOLD)}")
        lines.append(f"    原始总价:  {_c(f'¥{pkg.total_price:>10,.0f}', YELLOW)}")
        lines.append(f"    优惠节省:  {_c(f'-¥{pkg.total_savings:>9,.0f}', GREEN)} "
                     f"({_c(f'{pkg.total_savings/pkg.total_price*100:.1f}%', GREEN)} 折扣)")
        lines.append(f"    {_c('实付总价:  ¥{:>10,.0f}'.format(pkg.total_discounted), BOLD + GREEN)}")
        lines.append(f"    套餐成本:  ¥{pkg.total_cost:>10,.0f}")
        lines.append(f"    {_c('毛利金额:  ¥{:>10,.0f}'.format(pkg.gross_profit), BOLD)} "
                     f"({_c(f'毛利率 {pkg.gross_margin*100:.1f}%', CYAN)})")

        breakdown_section = self._render_validation_breakdown(pkg)
        if breakdown_section:
            lines.append("")
            lines.append(breakdown_section)

        warnings = [i for i in pkg.issues if i.level == "warning"
                    and not pkg.validation_breakdown
                    or (pkg.validation_breakdown and not any(
                        i in dim.issues
                        for dim in pkg.validation_breakdown.get_all_dimensions()
                    ))]
        return "\n".join(lines)

    def _render_invalid_packages(self, pkgs: List[Package]) -> str:
        lines = [self._section("❌ 不可组合方案及原因 (前10个)")]

        if not pkgs:
            lines.append(f"  {_c('✅ 未发现被拒绝的组合，所有候选套餐均通过验证', GREEN)}")
            return "\n".join(lines)

        for idx, pkg in enumerate(pkgs, 1):
            lines.append(f"\n  {_c(f'【失败方案 {idx}】  评分: {pkg.score:.1f}', BOLD)}")
            if pkg.items:
                items_str = ", ".join(
                    f"{CATEGORY_ICONS.get(it.product.category, '')}{it.product.name}"
                    for it in pkg.items[:8]
                )
                lines.append(f"  包含: {items_str}")
                lines.append(f"  总价: ¥{pkg.total_price:,.0f}  实付: ¥{pkg.total_discounted:,.0f}")

            breakdown_section = self._render_validation_breakdown(pkg)
            if breakdown_section:
                lines.append("")
                lines.append(breakdown_section)
            else:
                errors = [i for i in pkg.issues if i.level == "error"]
                if errors:
                    lines.append(f"  {_c('不可组合原因:', BOLD + LEVEL_STYLES.get('error', ''))}")
                    for err in errors:
                        detail = f" ({err.detail})" if err.detail else ""
                        lines.append(f"    {_c(f'✗ [{err.code}] {err.message}', LEVEL_STYLES.get('error', ''))}{detail}")
        return "\n".join(lines)

    def _render_inventory(self, impacts: List[InventoryImpact]) -> str:
        lines = [self._section("📊 库存占用情况")]

        if not impacts:
            lines.append(f"  暂无库存数据")
            return "\n".join(lines)

        lines.append(
            f"  {'产品ID':<12} {'类别':<8} {'产品名称':<20} "
            f"{'原可用':>6} {'占用':>6} {'剩余':>6} {'状态':<8}"
        )
        lines.append(f"  {'─' * 70}")

        for imp in impacts:
            icon = CATEGORY_ICONS.get(imp.category, "📌")
            pct = (imp.reserved / imp.before_available * 100) if imp.before_available > 0 else 0
            if pct >= 80:
                status = _c("🔴紧张", LEVEL_STYLES.get("error", ""))
            elif pct >= 50:
                status = _c("🟡适中", YELLOW)
            else:
                status = _c("🟢充足", GREEN)

            lines.append(
                f"  {imp.product_id:<12} {icon + imp.category.value:<8} "
                f"{imp.product_name[:20]:<20} "
                f"{imp.before_available:>6} {imp.reserved:>6} {imp.after_available:>6} {status}"
            )
        return "\n".join(lines)

    def _render_benchmark(self, report: PackageReport) -> str:
        lines = [self._section("📈 收益对比与客流影响分析")]
        b = report.benchmark

        upsell_pct = b.upsell_rate * 100
        revenue_delta = b.avg_package_price - b.avg_ticket_only_price
        profit_delta = b.avg_package_profit - b.avg_ticket_only_profit

        lines.append(f"\n  {_c('💵 经济对比 (单组游客):', BOLD)}")
        lines.append(f"  {'项目':<24} {'门票单独':>12} {'套餐组合':>12} {'增量':>12}")
        lines.append(f"  {'─' * 60}")
        lines.append(
            f"  {'客单价(¥)':<24} {b.avg_ticket_only_price:>12,.0f} "
            f"{b.avg_package_price:>12,.0f} {_c(f'+¥{revenue_delta:+,.0f}', GREEN):>12}"
        )
        lines.append(
            f"  {'毛利(¥)':<24} {b.avg_ticket_only_profit:>12,.0f} "
            f"{b.avg_package_profit:>12,.0f} {_c(f'+¥{profit_delta:+,.0f}', GREEN):>12}"
        )
        lines.append(
            f"  {'连带销售率':<24} {'--':>12} "
            f"{_c(f'+{upsell_pct:+.1f}%', BOLD + GREEN):>12} {'':>12}"
        )
        lines.append(
            f"  {'游客折扣率':<24} {'--':>12} "
            f"{_c(f'{b.visitor_savings_pct:.1f}%', CYAN):>12} {'':>12}"
        )

        lines.append(f"\n  {_c('🔄 淡旺季客流影响:', BOLD)}")
        lines.append(f"  {b.seasonality_impact}")

        if b.avg_package_price > 0:
            ratio = profit_delta / b.avg_ticket_only_profit if b.avg_ticket_only_profit > 0 else 0
            lines.append(f"\n  {_c('💡 经营建议:', BOLD)}")
            if ratio > 0.5:
                lines.append(f"  {_c('套餐模式显著提升毛利，建议作为核心产品推广', GREEN)}")
            elif ratio > 0:
                lines.append(f"  {_c('套餐有正向收益，可搭配销售策略优化', CYAN)}")
            else:
                lines.append(f"  {_c('套餐收益低于单独售票，建议调整品类组合或优惠策略', YELLOW)}")
            if b.upsell_rate > 1.0:
                lines.append(f"  {_c('连带消费超100%，吃住游购娱联动效果良好', GREEN)}")

        return "\n".join(lines)

    def render_json(self, report: PackageReport) -> str:
        """生成JSON格式报告"""
        data = {
            "timestamp": report.timestamp,
            "scenario": {
                "name": report.scenario.name,
                "description": report.scenario.description,
                "visitor": {
                    "profile": report.scenario.visitor.profile.value,
                    "adults": report.scenario.visitor.adults,
                    "children": report.scenario.visitor.children,
                    "seniors": report.scenario.visitor.seniors,
                    "total_people": report.scenario.visitor.total_people,
                },
                "stay_days": report.scenario.stay_days,
                "budget_min": report.scenario.budget_min,
                "budget_max": report.scenario.budget_max,
                "season": report.scenario.season.value,
                "date": report.scenario.date,
                "preferred_tags": report.scenario.preferred_tags,
                "excluded_tags": report.scenario.excluded_tags,
            },
            "recommendations": [
                self._pkg_to_dict(p) for p in report.recommendations
            ],
            "invalid_attempts": [
                self._pkg_to_dict(p) for p in report.invalid_attempts
            ],
            "inventory_impacts": [
                {
                    "product_id": i.product_id,
                    "product_name": i.product_name,
                    "category": i.category.value,
                    "before_available": i.before_available,
                    "reserved": i.reserved,
                    "after_available": i.after_available,
                }
                for i in report.inventory_impacts
            ],
            "benchmark": {
                "scenario_name": report.benchmark.scenario_name,
                "avg_ticket_only_price": report.benchmark.avg_ticket_only_price,
                "avg_ticket_only_profit": report.benchmark.avg_ticket_only_profit,
                "avg_package_price": report.benchmark.avg_package_price,
                "avg_package_profit": report.benchmark.avg_package_profit,
                "upsell_rate": report.benchmark.upsell_rate,
                "visitor_savings_pct": report.benchmark.visitor_savings_pct,
                "seasonality_impact": report.benchmark.seasonality_impact,
            },
            "validation_breakdowns": {
                pid: self._breakdown_to_dict(bd)
                for pid, bd in report.validation_breakdowns.items()
            },
            "profit_comparisons": {
                pid: {
                    "package_price": pc.package_price,
                    "package_profit": pc.package_profit,
                    "ticket_only_price": pc.ticket_only_price,
                    "ticket_only_profit": pc.ticket_only_profit,
                    "price_delta": pc.price_delta,
                    "profit_delta": pc.profit_delta,
                    "upsell_rate_pct": round(pc.upsell_rate * 100, 2),
                    "margin_pct": round(pc.margin * 100, 2),
                    "verdict": pc.verdict,
                    "detail": pc.detail,
                }
                for pid, pc in report.profit_comparisons.items()
            },
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def _dim_to_dict(self, dim: DimensionCheckResult) -> dict:
        return {
            "dimension": dim.dimension,
            "passed": dim.passed,
            "level": dim.level,
            "message": dim.message,
            "detail": dim.detail,
            "issues": [
                {
                    "level": i.level,
                    "code": i.code,
                    "message": i.message,
                    "products": i.products,
                    "detail": i.detail,
                }
                for i in dim.issues
            ],
        }

    def _breakdown_to_dict(self, bd: PackageValidationBreakdown) -> dict:
        return {
            "all_passed": bd.all_passed,
            "inventory": self._dim_to_dict(bd.inventory),
            "time_slot": self._dim_to_dict(bd.time_slot),
            "duplicate_rights": self._dim_to_dict(bd.duplicate_rights),
            "coupon_stacking": self._dim_to_dict(bd.coupon_stacking),
            "revenue": self._dim_to_dict(bd.revenue),
        }

    def _pkg_to_dict(self, pkg: Package) -> dict:
        result = {
            "id": pkg.id,
            "score": round(pkg.score, 2),
            "is_valid": pkg.is_valid,
            "items": [
                {
                    "product_id": it.product.id,
                    "product_name": it.product.name,
                    "category": it.product.category.value,
                    "price": it.product.price,
                    "quantity": it.quantity,
                    "subtotal": it.subtotal,
                    "discounted_price": it.discounted_price,
                    "applied_coupon": it.applied_coupon.name if it.applied_coupon else None,
                }
                for it in pkg.items
            ],
            "total_price": round(pkg.total_price, 2),
            "total_discounted": round(pkg.total_discounted, 2),
            "total_savings": round(pkg.total_savings, 2),
            "gross_profit": round(pkg.gross_profit, 2),
            "gross_margin": round(pkg.gross_margin * 100, 2),
            "issues": [
                {
                    "level": i.level,
                    "code": i.code,
                    "message": i.message,
                    "products": i.products,
                    "detail": i.detail,
                }
                for i in pkg.issues
            ],
        }
        if pkg.validation_breakdown:
            result["validation_breakdown"] = self._breakdown_to_dict(pkg.validation_breakdown)
        if pkg.profit_comparison:
            pc = pkg.profit_comparison
            result["profit_comparison"] = {
                "package_price": pc.package_price,
                "package_profit": pc.package_profit,
                "ticket_only_price": pc.ticket_only_price,
                "ticket_only_profit": pc.ticket_only_profit,
                "price_delta": pc.price_delta,
                "profit_delta": pc.profit_delta,
                "upsell_rate": round(pc.upsell_rate * 100, 2),
                "margin": round(pc.margin * 100, 2),
                "verdict": pc.verdict,
                "detail": pc.detail,
            }
        return result

    # ------------------------------------------------------------------
    # 策略对比报告
    # ------------------------------------------------------------------

    def render_comparison_text(self, comparison: StrategyComparison) -> str:
        """生成策略对比文本报告"""
        lines = []
        lines.append(self._render_comparison_header(comparison))
        lines.append(self._render_comparison_baseline(comparison))
        for idx, res in enumerate(comparison.results, 1):
            lines.append(self._render_strategy_detail(res, idx))
        lines.append(self._render_comparison_table(comparison))
        lines.append(self._render_comparison_advice(comparison))
        lines.append(f"\n{self._bar()}")
        lines.append(f"{_c(f'报告生成时间: {comparison.timestamp}', CYAN)}")
        return "\n".join(lines)

    def _render_comparison_header(self, comparison: StrategyComparison) -> str:
        cfg = comparison.config
        labels = " vs ".join(r.config.label for r in comparison.results)
        return (
            f"\n{self._bar()}\n"
            f"{_c('  ⚖️  景区经营策略对比  ', BOLD + HEADER)}\n"
            f"{_c('  SCENIC STRATEGY COMPARISON  ', HEADER)}\n"
            f"{self._bar()}\n"
            f"{_c(f'对比: {labels}', BOLD)}\n"
            f"{_c(f'场景: {cfg.name}', BOLD)}\n"
            f"{_c(f'描述: {cfg.description}', CYAN)}"
        )

    def _render_comparison_baseline(self, comparison: StrategyComparison) -> str:
        cfg = comparison.config
        v = cfg.visitor
        lines = [self._section("📋 对比基线 (同一批数据)")]
        lines.append(f"  {_c('游客画像:', BOLD)} {v.profile.value} "
                     f"(成人{v.adults}/儿童{v.children}/老人{v.seniors}，共{v.total_people}人)")
        lines.append(f"  {_c('停留天数:', BOLD)} {cfg.stay_days}天")
        lines.append(f"  {_c('基准预算:', BOLD)} {_c(f'¥{cfg.budget_min:,.0f}', GREEN)} ~ "
                     f"{_c(f'¥{cfg.budget_max:,.0f}', GREEN)}")
        lines.append(f"  {_c('出行日期:', BOLD)} {cfg.date}")
        if cfg.preferred_tags:
            lines.append(f"  {_c('偏好标签:', BOLD)} {', '.join(cfg.preferred_tags)}")
        if cfg.excluded_tags:
            lines.append(f"  {_c('排除标签:', BOLD)} {', '.join(cfg.excluded_tags)}")
        lines.append(f"  {_c('数据来源:', BOLD)} 同一批门票/住宿/演艺/文创/优惠券/库存")
        return "\n".join(lines)

    def _render_strategy_detail(self, res: StrategyResult, idx: int) -> str:
        sc = res.config
        lines = [self._section(f"▶ 策略{idx}：{sc.label}")]
        lines.append(f"  {_c('季节:', BOLD)} {SEASON_CN.get(sc.season, sc.season.value)}  "
                     f"{_c('优惠力度:', BOLD)} {sc.discount_intensity*100:.0f}%  "
                     f"{_c('库存压力:', BOLD)} {sc.inventory_pressure:.2f}  "
                     f"{_c('预算系数:', BOLD)} {sc.budget_multiplier:.2f}")
        if sc.description:
            lines.append(f"  {_c(sc.description, CYAN)}")

        top = res.top_package
        if not top:
            lines.append(f"  {_c('⚠️  未组合出符合预算与约束的有效套餐', YELLOW)}")
            for n in res.notes:
                lines.append(f"  - {n}")
            return "\n".join(lines)

        lines.append(f"\n  {_c('⭐ 推荐套餐:', BOLD)} 综合评分 {top.score:.1f}")
        for i, item in enumerate(top.items, 1):
            icon = CATEGORY_ICONS.get(item.product.category, "📌")
            qty_str = f" x{item.quantity}" if item.quantity > 1 else ""
            lines.append(
                f"    {i:2d}. {icon} {item.product.name:<28} "
                f"{_c(item.product.category.value, CYAN):<10} "
                f"¥{item.discounted_price:>7,.0f}{qty_str}"
            )

        lines.append(f"  {'─' * 60}")
        lines.append(f"  {_c('💰 经济指标 (策略调整后):', BOLD)}")
        lines.append(f"    套餐原价:   ¥{top.total_price:>10,.0f}")
        lines.append(f"    优惠券节省: {_c(f'-¥{top.total_savings:>9,.0f}', GREEN)}")
        if res.promotion_discount > 0:
            lines.append(f"    策略促销:   {_c(f'-¥{res.promotion_discount:>9,.0f}', GREEN)}")
        lines.append(f"    {_c('策略后实付: ¥{:>10,.0f}'.format(res.strategy_price), BOLD + GREEN)}")
        lines.append(f"    套餐成本:   ¥{res.strategy_cost:>10,.0f}")
        margin_pct = (res.strategy_profit / res.strategy_price * 100) if res.strategy_price > 0 else 0.0
        lines.append(f"    {_c('毛利金额:   ¥{:>10,.0f}'.format(res.strategy_profit), BOLD)} "
                     f"({_c(f'毛利率 {margin_pct:.1f}%', CYAN)})")
        lines.append(f"    {_c('游客累计节省: ¥{:>10,.0f}'.format(res.visitor_savings), BOLD + GREEN)} "
                     f"({_c(f'整体折扣 {res.discount_rate:.1f}%', CYAN)})")

        ti = res.traffic
        lines.append(f"\n  {_c('📊 客流影响:', BOLD)}")
        lines.append(f"    转化率: {ti.conversion_rate*100:.0f}%   "
                     f"复购倾向: {ti.repeat_rate*100:.0f}%   "
                     f"潜在客流带动: ~{int(ti.traffic_impact)}人次")
        lines.append(f"    库存紧张项: {res.inventory_tight_count} 个")

        for n in res.notes:
            lines.append(f"  - {_c(n, YELLOW)}")
        return "\n".join(lines)

    def _render_comparison_table(self, comparison: StrategyComparison) -> str:
        results = comparison.results
        if len(results) < 2:
            return ""
        a, b = results[0], results[1]
        label_a, label_b = a.config.label, b.config.label
        lines = [self._section("📈 策略对比汇总")]

        diff_title = f"差异({label_b}-{label_a})"
        lines.append(f"  {_c('指标', BOLD):<20} {label_a:>14} {label_b:>14} "
                     f"{_c(diff_title, BOLD):>16}")
        lines.append(f"  {'─' * 70}")

        rows = [
            ("推荐套餐实付(¥)", a.strategy_price, b.strategy_price, "{:,.0f}"),
            ("套餐毛利(¥)", a.strategy_profit, b.strategy_profit, "{:,.0f}"),
            ("游客节省(¥)", a.visitor_savings, b.visitor_savings, "{:,.0f}"),
            ("整体折扣率(%)", a.discount_rate, b.discount_rate, "{:.1f}"),
            ("预计转化率(%)", a.traffic.conversion_rate * 100,
             b.traffic.conversion_rate * 100, "{:.0f}"),
            ("潜在客流(人次)", a.traffic.traffic_impact, b.traffic.traffic_impact, "{:.0f}"),
            ("复购倾向(%)", a.traffic.repeat_rate * 100, b.traffic.repeat_rate * 100, "{:.0f}"),
            ("库存紧张项(个)", float(a.inventory_tight_count),
             float(b.inventory_tight_count), "{:.0f}"),
        ]
        for name, va, vb, fmt in rows:
            delta = vb - va
            sign = "+" if delta >= 0 else ""
            dcolor = GREEN if delta >= 0 else LEVEL_STYLES.get("error", "")
            lines.append(
                f"  {name:<20} {fmt.format(va):>14} {fmt.format(vb):>14} "
                f"{_c(f'{sign}{fmt.format(delta)}', dcolor):>16}"
            )
        return "\n".join(lines)

    def _render_comparison_advice(self, comparison: StrategyComparison) -> str:
        results = comparison.results
        lines = [self._section("💡 经营建议")]
        if len(results) < 2:
            return "\n".join(lines)
        a, b = results[0], results[1]
        la, lb = a.config.label, b.config.label

        higher = la if a.strategy_profit >= b.strategy_profit else lb
        lower = lb if higher == la else la
        lines.append(f"  {_c(f'单组毛利: {higher} 高于 {lower}', CYAN)}")

        if a.visitor_savings >= b.visitor_savings:
            msg = f"游客节省: {la} 更让利 (¥{a.visitor_savings:,.0f} ≥ ¥{b.visitor_savings:,.0f})"
        else:
            msg = f"游客节省: {lb} 更让利 (¥{b.visitor_savings:,.0f} > ¥{a.visitor_savings:,.0f})"
        lines.append(f"  {_c(msg, CYAN)}")

        if a.traffic.conversion_rate >= b.traffic.conversion_rate:
            msg = (f"客流转化率: {la} 更高 ({a.traffic.conversion_rate*100:.0f}% "
                   f"> {b.traffic.conversion_rate*100:.0f}%)")
        else:
            msg = (f"客流转化率: {lb} 更高 ({b.traffic.conversion_rate*100:.0f}% "
                   f"> {a.traffic.conversion_rate*100:.0f}%)")
        lines.append(f"  {_c(msg, CYAN)}")

        if b.inventory_tight_count > a.inventory_tight_count:
            msg = f"库存压力: {lb} 更紧 ({b.inventory_tight_count} > {a.inventory_tight_count} 项紧张)"
            lines.append(f"  {_c(msg, YELLOW)}")
        elif a.inventory_tight_count > b.inventory_tight_count:
            msg = f"库存压力: {la} 更紧 ({a.inventory_tight_count} > {b.inventory_tight_count} 项紧张)"
            lines.append(f"  {_c(msg, YELLOW)}")

        conclusion = "结论: 淡季宜用促销换客流、释放库存余量; 旺季宜控量保毛利、收紧库存配额"
        lines.append(f"  {_c(conclusion, GREEN)}")
        return "\n".join(lines)

    def render_comparison_json(self, comparison: StrategyComparison) -> str:
        """生成策略对比JSON报告"""
        cfg = comparison.config
        data = {
            "timestamp": comparison.timestamp,
            "name": cfg.name,
            "description": cfg.description,
            "baseline": {
                "visitor": {
                    "profile": cfg.visitor.profile.value,
                    "adults": cfg.visitor.adults,
                    "children": cfg.visitor.children,
                    "seniors": cfg.visitor.seniors,
                    "total_people": cfg.visitor.total_people,
                },
                "stay_days": cfg.stay_days,
                "budget_min": cfg.budget_min,
                "budget_max": cfg.budget_max,
                "date": cfg.date,
                "preferred_tags": cfg.preferred_tags,
                "excluded_tags": cfg.excluded_tags,
            },
            "strategies": [self._strategy_result_to_dict(r) for r in comparison.results],
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def _strategy_result_to_dict(self, res: StrategyResult) -> dict:
        sc = res.config
        margin = (res.strategy_profit / res.strategy_price * 100) if res.strategy_price > 0 else 0.0
        return {
            "key": sc.key,
            "label": sc.label,
            "season": sc.season.value,
            "discount_intensity": sc.discount_intensity,
            "inventory_pressure": sc.inventory_pressure,
            "budget_multiplier": sc.budget_multiplier,
            "description": sc.description,
            "recommended_package": self._pkg_to_dict(res.top_package) if res.top_package else None,
            "recommended_top3": [self._pkg_to_dict(p) for p in res.recommended],
            "economics": {
                "base_price": res.base_price,
                "promotion_discount": res.promotion_discount,
                "strategy_price": res.strategy_price,
                "strategy_cost": res.strategy_cost,
                "strategy_profit": res.strategy_profit,
                "base_profit": res.base_profit,
                "visitor_savings": res.visitor_savings,
                "discount_rate": res.discount_rate,
                "margin_pct": round(margin, 2),
            },
            "traffic": {
                "conversion_rate_pct": round(res.traffic.conversion_rate * 100, 2),
                "repeat_rate_pct": round(res.traffic.repeat_rate * 100, 2),
                "traffic_impact": round(res.traffic.traffic_impact, 2),
                "price_fit": round(res.traffic.price_fit, 3),
            },
            "inventory_tight_count": res.inventory_tight_count,
            "notes": res.notes,
        }

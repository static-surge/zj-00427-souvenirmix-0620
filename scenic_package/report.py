"""报告生成模块 - 格式化输出推荐套餐、不可组合原因、库存占用、收益对比"""

from typing import List
import json

from .models import (
    PackageReport, Package, PackageItem, ProductCategory,
    ValidationIssue, Scenario, Season, InventoryImpact,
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

    def _render_single_package(self, pkg: Package, idx: int) -> str:
        lines = []
        star = "⭐" * min(5, max(1, int(pkg.score / 50)))
        lines.append(f"\n  {_c(f'【方案 {idx}】 {star}  综合评分: {pkg.score:.1f}', BOLD + GREEN)}")
        lines.append(f"  {'─' * 60}")

        lines.append(f"  {_c('📦 套餐明细:', BOLD)}")
        for i, item in enumerate(pkg.items, 1):
            icon = CATEGORY_ICONS.get(item.product.category, "📌")
            cat_name = item.product.category.value
            qty_str = f" x{item.quantity}" if item.quantity > 1 else ""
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
                f"¥{item.product.price:>7.0f}{qty_str:<6} "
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

        warnings = [i for i in pkg.issues if i.level == "warning"]
        if warnings:
            lines.append(f"\n  {_c('⚠️  注意事项:', BOLD + YELLOW)}")
            for w in warnings:
                lines.append(f"    - {_c(w.message, YELLOW)}")

        return "\n".join(lines)

    def _render_invalid_packages(self, pkgs: List[Package]) -> str:
        lines = [self._section("❌ 不可组合方案及原因 (前10个)")]

        if not pkgs:
            lines.append(f"  {_c('✅ 未发现被拒绝的组合，所有候选套餐均通过验证', GREEN)}")
            return "\n".join(lines)

        for idx, pkg in enumerate(pkgs, 1):
            lines.append(f"\n  {_c(f'【失败方案 {idx}】', BOLD)}")
            if pkg.items:
                items_str = ", ".join(
                    f"{CATEGORY_ICONS.get(it.product.category, '')}{it.product.name}"
                    for it in pkg.items[:8]
                )
                lines.append(f"  包含: {items_str}")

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
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def _pkg_to_dict(self, pkg: Package) -> dict:
        return {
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

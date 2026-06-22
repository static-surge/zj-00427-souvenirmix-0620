"""收益计算器 - 毛利估算、游客节省、淡旺季客流影响分析"""

from typing import List, Dict, Tuple
from dataclasses import dataclass

from .models import (
    Package, PackageItem, Scenario, Season, BenchmarkComparison,
    InventoryImpact, ProductCategory, Ticket, Hotel,
    PackageProfitComparison, PackageValidationBreakdown,
    ValidationIssue, DimensionCheckResult, TrafficImpact,
    VisitorProfile,
)
from .data_loader import ScenicDataStore


SEASONALITY_FACTORS = {
    Season.PEAK: {
        "demand_multiplier": 1.5,
        "price_sensitivity": 0.7,
        "inventory_pressure": 1.3,
        "upsell_potential": 1.2,
    },
    Season.OFF_PEAK: {
        "demand_multiplier": 0.6,
        "price_sensitivity": 1.3,
        "inventory_pressure": 0.5,
        "upsell_potential": 1.8,
    },
    Season.FLAT: {
        "demand_multiplier": 1.0,
        "price_sensitivity": 1.0,
        "inventory_pressure": 1.0,
        "upsell_potential": 1.0,
    },
}


PROFILE_FACTORS = {
    "family": {"spend_multiplier": 1.3, "duration_factor": 1.5, "upsell_factor": 1.4},
    "couple": {"spend_multiplier": 1.1, "duration_factor": 1.2, "upsell_factor": 1.2},
    "solo": {"spend_multiplier": 0.8, "duration_factor": 0.9, "upsell_factor": 0.7},
    "elderly": {"spend_multiplier": 0.9, "duration_factor": 1.0, "upsell_factor": 0.8},
    "student": {"spend_multiplier": 0.7, "duration_factor": 1.1, "upsell_factor": 0.9},
    "photography": {"spend_multiplier": 1.2, "duration_factor": 1.3, "upsell_factor": 1.3},
    "culture": {"spend_multiplier": 1.0, "duration_factor": 1.2, "upsell_factor": 1.1},
    "adventure": {"spend_multiplier": 1.1, "duration_factor": 1.1, "upsell_factor": 1.0},
}


class ProfitCalculator:
    """收益计算器"""

    def __init__(self, data_store: ScenicDataStore):
        self.data_store = data_store

    @staticmethod
    def _is_child_ticket(t: Ticket) -> bool:
        tags = set(t.tags)
        return "儿童" in tags or "学生" in tags

    @staticmethod
    def _is_senior_ticket(t: Ticket) -> bool:
        tags = set(t.tags)
        return "老人" in tags or "老年" in tags

    @staticmethod
    def _is_adult_ticket(t: Ticket) -> bool:
        return not ProfitCalculator._is_child_ticket(t) and not ProfitCalculator._is_senior_ticket(t)

    def calculate_benchmark(self, scenario: Scenario,
                            packages: List[Package]) -> BenchmarkComparison:
        """计算基准对比数据"""
        people = scenario.visitor.total_people
        adults = scenario.visitor.adults
        children = scenario.visitor.children
        seniors = scenario.visitor.seniors
        days = scenario.stay_days
        profile_key = scenario.visitor.profile.value
        season = scenario.season

        tickets = self.data_store.tickets
        base_ticket_revenue = 0.0
        base_ticket_cost = 0.0

        if tickets:
            suitable = [t for t in tickets
                        if not t.suitable_profiles or scenario.visitor.profile in t.suitable_profiles]
            calc_tickets = suitable if suitable else tickets

            adult_ts = [t for t in calc_tickets if self._is_adult_ticket(t)]
            child_ts = [t for t in calc_tickets if self._is_child_ticket(t)]
            senior_ts = [t for t in calc_tickets if self._is_senior_ticket(t)]

            if adults + seniors > 0 and adult_ts:
                avg_a_price = sum(t.price for t in adult_ts) / len(adult_ts)
                avg_a_cost = sum(t.cost for t in adult_ts) / len(adult_ts)
                base_ticket_revenue += avg_a_price * (adults + seniors)
                base_ticket_cost += avg_a_cost * (adults + seniors)

            if children > 0 and child_ts:
                avg_c_price = sum(t.price for t in child_ts) / len(child_ts)
                avg_c_cost = sum(t.cost for t in child_ts) / len(child_ts)
                base_ticket_revenue += avg_c_price * children
                base_ticket_cost += avg_c_cost * children
            elif children > 0 and adult_ts:
                avg_a_price = sum(t.price for t in adult_ts) / len(adult_ts)
                avg_a_cost = sum(t.cost for t in adult_ts) / len(adult_ts)
                base_ticket_revenue += avg_a_price * children
                base_ticket_cost += avg_a_cost * children

            if seniors > 0 and senior_ts:
                avg_s_price = sum(t.price for t in senior_ts) / len(senior_ts)
                avg_s_cost = sum(t.cost for t in senior_ts) / len(senior_ts)
                already_senior = sum(t.price for t in senior_ts) / len(senior_ts) if senior_ts else 0
                pass

            if base_ticket_revenue == 0:
                avg_ticket_price = sum(t.price for t in calc_tickets) / len(calc_tickets)
                avg_ticket_cost = sum(t.cost for t in calc_tickets) / len(calc_tickets)
                base_ticket_revenue = avg_ticket_price * people
                base_ticket_cost = avg_ticket_cost * people

        base_ticket_profit = base_ticket_revenue - base_ticket_cost

        if packages:
            avg_pkg_price = sum(p.total_discounted for p in packages) / len(packages)
            avg_pkg_profit = sum(p.gross_profit for p in packages) / len(packages)
        else:
            avg_pkg_price = base_ticket_revenue * 2
            avg_pkg_profit = base_ticket_profit * 1.5

        upsell_rate = (avg_pkg_price - base_ticket_revenue) / base_ticket_revenue if base_ticket_revenue > 0 else 0

        total_savings = sum(p.total_savings for p in packages) / len(packages) if packages else 0
        visitor_savings_pct = (total_savings / avg_pkg_price * 100) if avg_pkg_price > 0 else 0

        season_impact = self._analyze_seasonality_impact(scenario, packages)

        return BenchmarkComparison(
            scenario_name=scenario.name,
            avg_ticket_only_price=round(base_ticket_revenue, 2),
            avg_ticket_only_profit=round(base_ticket_profit, 2),
            avg_package_price=round(avg_pkg_price, 2),
            avg_package_profit=round(avg_pkg_profit, 2),
            upsell_rate=round(upsell_rate, 4),
            visitor_savings_pct=round(visitor_savings_pct, 2),
            seasonality_impact=season_impact,
        )

    def calculate_traffic_impact(self, scenario: Scenario,
                                reference_price: float) -> TrafficImpact:
        """计算结构化客流影响指标

        reference_price 用于评估价格契合度: 传套餐均价可得基准客流,
        传策略调整后实付价可反映促销/控量对转化的影响。
        """
        season = scenario.season
        factors = SEASONALITY_FACTORS[season]
        profile_key = scenario.visitor.profile.value
        p_factors = PROFILE_FACTORS.get(profile_key, PROFILE_FACTORS["solo"])

        budget_mid = (scenario.budget_min + scenario.budget_max) / 2
        price_fit = 1 - abs(reference_price - budget_mid) / (budget_mid + 1)
        price_fit = max(0.0, min(1.0, price_fit))

        conversion_rate = 0.3 + 0.4 * price_fit * factors["price_sensitivity"]
        repeat_rate = 0.1 + 0.15 * factors["upsell_potential"] * p_factors["upsell_factor"]
        people = scenario.visitor.total_people
        traffic_impact = people * factors["demand_multiplier"] * conversion_rate

        return TrafficImpact(
            season=season,
            demand_multiplier=factors["demand_multiplier"],
            price_sensitivity=factors["price_sensitivity"],
            inventory_pressure=factors["inventory_pressure"],
            price_fit=price_fit,
            conversion_rate=conversion_rate,
            repeat_rate=repeat_rate,
            traffic_impact=traffic_impact,
        )

    def _describe_traffic_impact(self, ti: TrafficImpact) -> str:
        """将客流影响指标转为可读文本"""
        factors = SEASONALITY_FACTORS[ti.season]
        parts = []
        if ti.season == Season.PEAK:
            parts.append(f"旺季客流加成: +{int((ti.demand_multiplier-1)*100)}%")
            parts.append(f"预计转化率: {ti.conversion_rate*100:.0f}% (对价格较不敏感)")
            parts.append(f"库存压力: 较高(系数 {ti.inventory_pressure})")
        elif ti.season == Season.OFF_PEAK:
            parts.append(f"淡季客流折减: {int(ti.demand_multiplier*100)}%")
            parts.append(f"预计转化率: {ti.conversion_rate*100:.0f}% (价格敏感度高)")
            parts.append(f"套餐对淡季拉动: +{int((factors['upsell_potential']-1)*100)}% 附加消费")
        else:
            parts.append(f"平季客流: 基准水平")
            parts.append(f"预计转化率: {ti.conversion_rate*100:.0f}%")

        parts.append(f"预计复购倾向: {ti.repeat_rate*100:.0f}%")
        parts.append(f"潜在客流带动: ~{int(ti.traffic_impact)}人次(含同行者)")

        return "; ".join(parts)

    def _analyze_seasonality_impact(self, scenario: Scenario,
                                    packages: List[Package]) -> str:
        """分析淡旺季客流影响"""
        avg_pkg = sum(p.total_discounted for p in packages) / len(packages) if packages else 0
        ti = self.calculate_traffic_impact(scenario, avg_pkg)
        return self._describe_traffic_impact(ti)

    def calculate_inventory_impact(self, packages: List[Package],
                                   scenario: Scenario) -> List[InventoryImpact]:
        """计算库存占用情况"""
        impacts: Dict[str, InventoryImpact] = {}
        people = scenario.visitor.total_people

        for pkg in packages:
            for item in pkg.items:
                pid = item.product.id
                if pid not in impacts:
                    inv = self.data_store.get_inventory(pid)
                    impacts[pid] = InventoryImpact(
                        product_id=pid,
                        product_name=item.product.name,
                        category=item.product.category,
                        before_available=inv.available,
                        reserved=0,
                        after_available=inv.available,
                    )
                impacts[pid].reserved += item.quantity

        result = []
        for pid, imp in impacts.items():
            imp.after_available = max(0, imp.before_available - imp.reserved)
            result.append(imp)

        result.sort(key=lambda x: (x.category.value, x.reserved), reverse=True)
        return result

    def _get_ticket_only_baseline(self, scenario: Scenario) -> Tuple[float, float]:
        """获取门票单独销售的基准(客单价, 毛利) - 按成人/儿童/老人人群拆分计算"""
        adults = scenario.visitor.adults
        children = scenario.visitor.children
        seniors = scenario.visitor.seniors
        total = scenario.visitor.total_people
        tickets = self.data_store.tickets
        if not tickets:
            return 0.0, 0.0
        suitable = [t for t in tickets
                    if not t.suitable_profiles or scenario.visitor.profile in t.suitable_profiles]
        calc_tickets = suitable if suitable else tickets

        adult_ts = [t for t in calc_tickets if self._is_adult_ticket(t)]
        child_ts = [t for t in calc_tickets if self._is_child_ticket(t)]
        senior_ts = [t for t in calc_tickets if self._is_senior_ticket(t)]

        total_revenue = 0.0
        total_cost = 0.0

        if adults + seniors > 0 and adult_ts:
            avg_a_price = sum(t.price for t in adult_ts) / len(adult_ts)
            avg_a_cost = sum(t.cost for t in adult_ts) / len(adult_ts)
            total_revenue += avg_a_price * (adults + seniors)
            total_cost += avg_a_cost * (adults + seniors)

        if children > 0:
            if child_ts:
                avg_c_price = sum(t.price for t in child_ts) / len(child_ts)
                avg_c_cost = sum(t.cost for t in child_ts) / len(child_ts)
            elif adult_ts:
                avg_c_price = sum(t.price for t in adult_ts) / len(adult_ts)
                avg_c_cost = sum(t.cost for t in adult_ts) / len(adult_ts)
            else:
                avg_c_price = 0
                avg_c_cost = 0
            total_revenue += avg_c_price * children
            total_cost += avg_c_cost * children

        if total_revenue == 0:
            avg_ticket_price = sum(t.price for t in calc_tickets) / len(calc_tickets)
            avg_ticket_cost = sum(t.cost for t in calc_tickets) / len(calc_tickets)
            total_revenue = avg_ticket_price * total
            total_cost = avg_ticket_cost * total

        return (total_revenue, total_revenue - total_cost)

    def calculate_package_profit_comparison(
            self, package: Package, scenario: Scenario) -> PackageProfitComparison:
        """计算单套餐收益对比 - 与门票单独销售对比"""
        ticket_price, ticket_profit = self._get_ticket_only_baseline(scenario)
        pkg_price = package.total_discounted
        pkg_profit = package.gross_profit

        price_delta = pkg_price - ticket_price
        profit_delta = pkg_profit - ticket_profit
        upsell_rate = (price_delta / ticket_price) if ticket_price > 0 else 0.0
        margin = package.gross_margin

        if profit_delta > 0 and margin > 0.3:
            verdict = "收益显著优于单卖门票"
            detail = (f"毛利增加 ¥{profit_delta:+.0f}，毛利率 {margin*100:.1f}%，"
                      f"适合作为主推套餐")
        elif profit_delta > 0:
            verdict = "收益优于单卖门票"
            detail = (f"毛利增加 ¥{profit_delta:+.0f}，连带销售率 {upsell_rate*100:+.1f}%")
        elif abs(profit_delta) < 0.01:
            verdict = "收益与单卖门票持平"
            detail = "建议优化品类组合以提升毛利"
        else:
            verdict = "收益低于单卖门票"
            detail = (f"毛利减少 ¥{profit_delta:+.0f}，建议调整优惠策略或替换高毛利产品")

        return PackageProfitComparison(
            package_price=round(pkg_price, 2),
            package_profit=round(pkg_profit, 2),
            ticket_only_price=round(ticket_price, 2),
            ticket_only_profit=round(ticket_profit, 2),
            price_delta=round(price_delta, 2),
            profit_delta=round(profit_delta, 2),
            upsell_rate=round(upsell_rate, 4),
            margin=round(margin, 4),
            verdict=verdict,
            detail=detail,
        )

    def populate_revenue_dimension(
            self, package: Package, scenario: Scenario,
            breakdown: PackageValidationBreakdown) -> None:
        """根据单套餐收益对比结果填充 breakdown 的 revenue 维度"""
        comp = self.calculate_package_profit_comparison(package, scenario)
        package.profit_comparison = comp

        issues: List[ValidationIssue] = []
        if comp.profit_delta < 0:
            issues.append(ValidationIssue(
                level="warning",
                code="REVENUE_BELOW_BASELINE",
                message=f"收益低于单卖门票（少赚 ¥{abs(comp.profit_delta):.0f}）",
                products=[],
                detail=comp.detail,
            ))
            breakdown.revenue = DimensionCheckResult(
                dimension="revenue",
                passed=True,
                level="warning",
                message="收益低于单卖门票（有警告）",
                detail=comp.detail,
                issues=issues,
            )
        elif abs(comp.profit_delta) < 0.01:
            issues.append(ValidationIssue(
                level="warning",
                code="REVENUE_EQUAL_BASELINE",
                message="收益与单卖门票持平",
                products=[],
                detail=comp.detail,
            ))
            breakdown.revenue = DimensionCheckResult(
                dimension="revenue",
                passed=True,
                level="warning",
                message="收益与单卖门票持平（有警告）",
                detail=comp.detail,
                issues=issues,
            )
        else:
            breakdown.revenue = DimensionCheckResult(
                dimension="revenue",
                passed=True,
                level="info",
                message=comp.verdict,
                detail=comp.detail,
                issues=issues,
            )

    def calculate_detailed_metrics(self, package: Package,
                                   scenario: Scenario) -> Dict[str, float]:
        """计算套餐详细指标"""
        people = scenario.visitor.total_people
        per_person_price = package.total_discounted / people if people > 0 else 0
        per_person_profit = package.gross_profit / people if people > 0 else 0
        per_day_price = package.total_discounted / scenario.stay_days if scenario.stay_days > 0 else 0

        category_breakdown: Dict[str, Dict[str, float]] = {}
        for item in package.items:
            cat_name = item.product.category.value
            if cat_name not in category_breakdown:
                category_breakdown[cat_name] = {"revenue": 0, "cost": 0, "profit": 0, "savings": 0}
            category_breakdown[cat_name]["revenue"] += item.discounted_price
            category_breakdown[cat_name]["cost"] += item.cost
            category_breakdown[cat_name]["profit"] += (item.discounted_price - item.cost)
            category_breakdown[cat_name]["savings"] += item.savings

        return {
            "per_person_price": round(per_person_price, 2),
            "per_person_profit": round(per_person_profit, 2),
            "per_day_price": round(per_day_price, 2),
            "savings_per_person": round(package.total_savings / people if people > 0 else 0, 2),
            "discount_rate": round((package.total_savings / package.total_price * 100)
                                   if package.total_price > 0 else 0, 2),
            "category_breakdown": category_breakdown,
        }

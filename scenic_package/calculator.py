"""收益计算器 - 毛利估算、游客节省、淡旺季客流影响分析"""

from typing import List, Dict, Tuple
from dataclasses import dataclass

from .models import (
    Package, PackageItem, Scenario, Season, BenchmarkComparison,
    InventoryImpact, ProductCategory, Ticket, Hotel,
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

    def calculate_benchmark(self, scenario: Scenario,
                            packages: List[Package]) -> BenchmarkComparison:
        """计算基准对比数据"""
        people = scenario.visitor.total_people
        days = scenario.stay_days
        profile_key = scenario.visitor.profile.value
        season = scenario.season

        tickets = self.data_store.tickets
        avg_ticket_price = 0.0
        avg_ticket_cost = 0.0
        if tickets:
            suitable = [t for t in tickets
                        if not t.suitable_profiles or scenario.visitor.profile in t.suitable_profiles]
            calc_tickets = suitable if suitable else tickets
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

    def _analyze_seasonality_impact(self, scenario: Scenario,
                                    packages: List[Package]) -> str:
        """分析淡旺季客流影响"""
        season = scenario.season
        factors = SEASONALITY_FACTORS[season]
        profile_key = scenario.visitor.profile.value
        p_factors = PROFILE_FACTORS.get(profile_key, PROFILE_FACTORS["solo"])

        avg_pkg = sum(p.total_discounted for p in packages) / len(packages) if packages else 0
        budget_mid = (scenario.budget_min + scenario.budget_max) / 2
        price_fit = 1 - abs(avg_pkg - budget_mid) / (budget_mid + 1)
        price_fit = max(0, min(1, price_fit))

        conversion_rate = 0.3 + 0.4 * price_fit * factors["price_sensitivity"]
        repeat_rate = 0.1 + 0.15 * factors["upsell_potential"] * p_factors["upsell_factor"]

        people = scenario.visitor.total_people
        traffic_impact = people * factors["demand_multiplier"] * conversion_rate

        parts = []
        if season == Season.PEAK:
            parts.append(f"旺季客流加成: +{int((factors['demand_multiplier']-1)*100)}%")
            parts.append(f"预计转化率: {conversion_rate*100:.0f}% (对价格较不敏感)")
            parts.append(f"库存压力: 较高(系数 {factors['inventory_pressure']})")
        elif season == Season.OFF_PEAK:
            parts.append(f"淡季客流折减: {int(factors['demand_multiplier']*100)}%")
            parts.append(f"预计转化率: {conversion_rate*100:.0f}% (价格敏感度高)")
            parts.append(f"套餐对淡季拉动: +{int((factors['upsell_potential']-1)*100)}% 附加消费")
        else:
            parts.append(f"平季客流: 基准水平")
            parts.append(f"预计转化率: {conversion_rate*100:.0f}%")

        parts.append(f"预计复购倾向: {repeat_rate*100:.0f}%")
        parts.append(f"潜在客流带动: ~{int(traffic_impact)}人次(含同行者)")

        return "; ".join(parts)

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

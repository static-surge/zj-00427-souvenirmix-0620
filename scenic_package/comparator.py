"""经营策略对比引擎 - 同一批数据在淡季促销/旺季控量等策略下的套餐与收益对比"""

import copy
from typing import List

from .models import (
    ComparisonConfig, StrategyConfig, StrategyResult, StrategyComparison,
    Scenario, Package, PackageValidationBreakdown,
)
from .data_loader import ScenicDataStore
from .composer import PackageComposer
from .calculator import ProfitCalculator


class StrategyComparator:
    """策略对比引擎

    对同一批门票/住宿/演艺/文创数据，分别施加不同策略
    (客流季节、库存余量压力、优惠力度)，输出各策略下的
    推荐套餐、毛利、游客节省与客流影响，再汇总差异。
    """

    def __init__(self, data_store: ScenicDataStore):
        self.data_store = data_store

    def compare(self, config: ComparisonConfig) -> StrategyComparison:
        """对配置中的每个策略运行组合与收益计算"""
        results: List[StrategyResult] = []
        for strat in config.strategies:
            results.append(self._run_strategy(config, strat))
        return StrategyComparison(config=config, results=results)

    def _run_strategy(self, config: ComparisonConfig,
                      strat: StrategyConfig) -> StrategyResult:
        # 深拷贝同一批数据，使各策略互不干扰
        ds = copy.deepcopy(self.data_store)
        self._apply_inventory_pressure(ds, strat.inventory_pressure)

        scenario = self._build_scenario(config, strat)

        composer = PackageComposer(ds)
        valid, invalid = composer.compose(scenario)

        calc = ProfitCalculator(ds)
        for pkg in valid + invalid:
            if not pkg.validation_breakdown:
                pkg.validation_breakdown = PackageValidationBreakdown()
            calc.populate_revenue_dimension(pkg, scenario, pkg.validation_breakdown)

        benchmark = calc.calculate_benchmark(scenario, valid)
        inv_impacts = calc.calculate_inventory_impact(valid, scenario)

        top = valid[0] if valid else None
        notes: List[str] = []
        if not valid:
            notes.append("当前策略下未组合出符合预算与约束的有效套餐")

        # 策略调整后的经济指标：在套餐实付基础上叠加策略促销优惠
        base_price = top.total_discounted if top else 0.0
        promotion_discount = round(base_price * strat.discount_intensity, 2)
        strategy_price = round(base_price - promotion_discount, 2)
        strategy_cost = top.total_cost if top else 0.0
        strategy_profit = round(strategy_price - strategy_cost, 2)
        base_profit = top.gross_profit if top else 0.0
        visitor_savings = round(
            (top.total_savings + promotion_discount) if top else 0.0, 2)
        total_price = top.total_price if top else 0.0
        discount_rate = round(
            ((total_price - strategy_price) / total_price * 100)
            if total_price > 0 else 0.0, 2)

        # 客流影响：以策略后实付价作为价格契合度参考
        ref_price = strategy_price if strategy_price > 0 else (
            (config.budget_min + config.budget_max) / 2)
        traffic = calc.calculate_traffic_impact(scenario, ref_price)

        tight = sum(
            1 for imp in inv_impacts
            if imp.before_available > 0 and imp.reserved / imp.before_available >= 0.8)

        if strat.inventory_pressure > 1.0 and tight > 0:
            notes.append(f"控量策略收紧库存配额，{tight} 项产品库存紧张")
        if strat.discount_intensity > 0 and top:
            notes.append(
                f"促销让利 {strat.discount_intensity*100:.0f}%，单组游客多省 ¥{promotion_discount:,.0f}")

        return StrategyResult(
            config=strat,
            scenario=scenario,
            recommended=valid[:3],
            top_package=top,
            base_price=round(base_price, 2),
            promotion_discount=promotion_discount,
            strategy_price=strategy_price,
            strategy_cost=round(strategy_cost, 2),
            strategy_profit=strategy_profit,
            base_profit=round(base_profit, 2),
            visitor_savings=visitor_savings,
            discount_rate=discount_rate,
            traffic=traffic,
            benchmark=benchmark,
            inventory_impacts=inv_impacts,
            inventory_tight_count=tight,
            notes=notes,
        )

    def _apply_inventory_pressure(self, ds: ScenicDataStore, pressure: float) -> None:
        """按库存余量压力系数缩放各产品配额

        pressure > 1: 收紧控量(可售配额变小)
        pressure < 1: 释放余量(可售配额变大)
        """
        if abs(pressure - 1.0) < 1e-6:
            return
        factor = 1.0 / pressure
        for inv in ds.inventory.values():
            inv.peak_allocation = max(0.05, min(0.95, inv.peak_allocation * factor))
            inv.offpeak_allocation = max(0.05, min(0.95, inv.offpeak_allocation * factor))

    def _build_scenario(self, config: ComparisonConfig,
                        strat: StrategyConfig) -> Scenario:
        bmin = config.budget_min * strat.budget_multiplier
        bmax = config.budget_max * strat.budget_multiplier
        if bmax <= bmin:
            bmax = bmin + 1
        return Scenario(
            name=f"{config.name} · {strat.label}",
            description=strat.description or config.description,
            visitor=config.visitor,
            stay_days=config.stay_days,
            budget_min=bmin,
            budget_max=bmax,
            season=strat.season,
            date=config.date,
            preferred_tags=list(config.preferred_tags),
            excluded_tags=list(config.excluded_tags),
        )

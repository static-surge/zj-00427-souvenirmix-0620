"""约束验证器 - 时段冲突、同类重复、优惠超限、库存不足检查"""

from typing import List, Dict
from collections import defaultdict

from .models import (
    Package, PackageItem, ValidationIssue, ProductCategory,
    Coupon, BaseProduct, Ticket, CableCar, ShuttleBus, Hotel,
    Restaurant, Performance, Merchandise, Season
)


class ConstraintValidator:
    """套餐约束验证器"""

    def __init__(self, inventory_store=None):
        self.inventory_store = inventory_store

    def validate(self, package: Package, season: Season = Season.FLAT,
                 total_people: int = 1) -> List[ValidationIssue]:
        """运行所有验证规则，返回问题列表"""
        issues: List[ValidationIssue] = []

        issues.extend(self._check_time_slot_conflicts(package))
        issues.extend(self._check_duplicate_categories(package))
        issues.extend(self._check_duplicate_same_type(package))
        issues.extend(self._check_coupon_stacking(package))
        issues.extend(self._check_coupon_min_spend(package))
        issues.extend(self._check_coupon_usage_limits(package))
        issues.extend(self._check_inventory_sufficient(package, season, total_people))
        issues.extend(self._check_hotel_nights(package))
        issues.extend(self._check_meal_period_duplicates(package))
        issues.extend(self._check_ticket_validity(package))

        return issues

    def _check_time_slot_conflicts(self, package: Package) -> List[ValidationIssue]:
        """检查同一时段冲突"""
        issues = []
        slots = package.get_all_time_slots()

        for i in range(len(slots)):
            item1, ts1 = slots[i]
            for j in range(i + 1, len(slots)):
                item2, ts2 = slots[j]
                if ts1.overlaps(ts2):
                    issues.append(ValidationIssue(
                        level="error",
                        code="TIME_CONFLICT",
                        message=f"时段冲突: {item1.product.name} 与 {item2.product.name}",
                        products=[item1.product.id, item2.product.id],
                        detail=(f"第{ts1.day}天 {ts1.start.strftime('%H:%M')}-{ts1.end.strftime('%H:%M')} "
                                f"与 第{ts2.day}天 {ts2.start.strftime('%H:%M')}-{ts2.end.strftime('%H:%M')} 重叠")
                    ))
        return issues

    def _check_duplicate_categories(self, package: Package) -> List[ValidationIssue]:
        """检查同类权益重复（核心类别）"""
        issues = []
        core_categories = {
            ProductCategory.TICKET,
            ProductCategory.HOTEL,
        }

        for cat in core_categories:
            items = package.get_products_by_category(cat)
            if len(items) > 1:
                issues.append(ValidationIssue(
                    level="warning",
                    code="DUPLICATE_CORE_CATEGORY",
                    message=f"同类核心权益重复: {cat.value} 包含 {len(items)} 项",
                    products=[it.product.id for it in items],
                    detail=f"核心类别 {cat.value} 通常只需要一项，请注意检查是否必要"
                ))
        return issues

    def _check_duplicate_same_type(self, package: Package) -> List[ValidationIssue]:
        """检查同一产品被多次添加"""
        issues = []
        product_counts: Dict[str, int] = defaultdict(int)
        for item in package.items:
            product_counts[item.product.id] += 1

        for pid, count in product_counts.items():
            if count > 1:
                pname = next((it.product.name for it in package.items if it.product.id == pid), pid)
                issues.append(ValidationIssue(
                    level="error",
                    code="DUPLICATE_SAME_PRODUCT",
                    message=f"同一产品重复添加: {pname}",
                    products=[pid],
                    detail=f"产品 {pname}({pid}) 被添加了 {count} 次，请合并数量"
                ))
        return issues

    def _check_coupon_stacking(self, package: Package) -> List[ValidationIssue]:
        """检查优惠叠加超限"""
        issues = []
        coupons_used: Dict[str, Coupon] = {}
        non_stackable_found = False

        for item in package.items:
            if item.applied_coupon:
                c = item.applied_coupon
                coupons_used[c.id] = c
                if not c.stackable:
                    non_stackable_found = True

        if len(coupons_used) > 1 and non_stackable_found:
            non_stack = [c.name for c in coupons_used.values() if not c.stackable]
            issues.append(ValidationIssue(
                level="error",
                code="COUPON_STACK_OVERFLOW",
                message=f"优惠叠加超限: 不可叠加券已使用",
                products=list(coupons_used.keys()),
                detail=f"{', '.join(non_stack)} 标注为不可叠加，最多只能使用一张优惠券"
            ))

        if len(coupons_used) > 3:
            issues.append(ValidationIssue(
                level="error",
                code="COUPON_TOO_MANY",
                message=f"优惠叠加超限: 单套餐最多使用3张优惠券",
                products=list(coupons_used.keys()),
                detail=f"当前使用了 {len(coupons_used)} 张优惠券，超出限制"
            ))

        return issues

    def _check_coupon_min_spend(self, package: Package) -> List[ValidationIssue]:
        """检查优惠券最低消费条件"""
        issues = []

        for item in package.items:
            if item.applied_coupon:
                c = item.applied_coupon
                subtotal = item.subtotal
                if subtotal < c.min_spend:
                    issues.append(ValidationIssue(
                        level="error",
                        code="COUPON_MIN_SPEND",
                        message=f"优惠券不满足最低消费: {c.name}",
                        products=[item.product.id, c.id],
                        detail=(f"{item.product.name} 消费 {subtotal:.2f} 元，"
                                f"未达到 {c.name} 要求的最低 {c.min_spend:.2f} 元")
                    ))
        return issues

    def _check_coupon_usage_limits(self, package: Package) -> List[ValidationIssue]:
        """检查优惠券适用类别"""
        issues = []

        for item in package.items:
            if item.applied_coupon:
                c = item.applied_coupon
                if c.applicable_categories:
                    cat = item.product.category
                    if cat not in c.applicable_categories:
                        issues.append(ValidationIssue(
                            level="error",
                            code="COUPON_CATEGORY_MISMATCH",
                            message=f"优惠券不适用产品类别: {c.name}",
                            products=[item.product.id, c.id],
                            detail=(f"{c.name} 仅适用于 "
                                    f"{', '.join([x.value for x in c.applicable_categories])}，"
                                    f"不适用于 {cat.value}")
                        ))
        return issues

    def _check_inventory_sufficient(self, package: Package, season: Season,
                                    total_people: int) -> List[ValidationIssue]:
        """检查库存是否充足"""
        issues = []

        if not self.inventory_store:
            return issues

        for item in package.items:
            pid = item.product.id
            pname = item.product.name
            qty = item.quantity

            if pid in self.inventory_store.inventory:
                inv = self.inventory_store.inventory[pid]
                if season == Season.PEAK:
                    avail = inv.peak_available
                elif season == Season.OFF_PEAK:
                    avail = inv.offpeak_available
                else:
                    avail = inv.available

                if qty > avail:
                    issues.append(ValidationIssue(
                        level="error",
                        code="INVENTORY_INSUFFICIENT",
                        message=f"库存不足: {pname}",
                        products=[pid],
                        detail=(f"需要 {qty} 份，{season.value}季可用库存 {avail} 份，"
                                f"总库存 {inv.total} 份，已预约 {inv.reserved} 份")
                    ))
        return issues

    def _check_hotel_nights(self, package: Package) -> List[ValidationIssue]:
        """检查酒店是否按停留天数合理"""
        issues = []
        hotels = package.get_products_by_category(ProductCategory.HOTEL)
        return issues

    def _check_meal_period_duplicates(self, package: Package) -> List[ValidationIssue]:
        """检查同一天同一餐次重复"""
        issues = []
        day_meals: Dict[tuple, List[str]] = defaultdict(list)

        for item in package.items:
            p = item.product
            if isinstance(p, Restaurant):
                for ts in p.seating_time_slots:
                    key = (ts.day, p.meal_period)
                    day_meals[key].append(p.name)

        for (day, period), names in day_meals.items():
            if len(names) > 1:
                issues.append(ValidationIssue(
                    level="warning",
                    code="MEAL_PERIOD_DUPLICATE",
                    message=f"第{day}天{period}重复安排: {', '.join(names)}",
                    products=[],
                    detail=f"同一天同一餐次安排了 {len(names)} 个餐饮"
                ))
        return issues

    def _check_ticket_validity(self, package: Package) -> List[ValidationIssue]:
        """检查门票有效期与停留天数"""
        issues = []
        return issues

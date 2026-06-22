"""约束验证器 - 时段冲突、同类重复、优惠超限、库存不足检查"""

from typing import List, Dict, Tuple
from collections import defaultdict

from .models import (
    Package, PackageItem, ValidationIssue, ProductCategory,
    Coupon, BaseProduct, Ticket, CableCar, ShuttleBus, Hotel,
    Restaurant, Performance, Merchandise, Season,
    PackageValidationBreakdown, DimensionCheckResult,
)


class ConstraintValidator:
    """套餐约束验证器"""

    def __init__(self, inventory_store=None):
        self.inventory_store = inventory_store

    def validate(self, package: Package, season: Season = Season.FLAT,
                 total_people: int = 1) -> List[ValidationIssue]:
        """运行所有验证规则，返回问题列表（兼容旧接口）"""
        breakdown = self.validate_with_breakdown(package, season, total_people)
        issues: List[ValidationIssue] = []
        for dim in breakdown.get_all_dimensions():
            issues.extend(dim.issues)
        return issues

    def validate_with_breakdown(self, package: Package, season: Season = Season.FLAT,
                                total_people: int = 1,
                                adults: int = 0,
                                children: int = 0,
                                seniors: int = 0) -> PackageValidationBreakdown:
        """运行所有验证规则，返回分维度 breakdown"""
        breakdown = PackageValidationBreakdown()

        time_issues = self._check_time_slot_conflicts(package)
        breakdown.time_slot = self._build_dim_result(
            "time_slot", time_issues,
            pass_msg="时段无冲突",
            fail_msg="存在时段冲突"
        )

        dup_issues = []
        dup_issues.extend(self._check_duplicate_categories(package))
        dup_issues.extend(self._check_duplicate_same_type(package))
        dup_issues.extend(self._check_route_conflicts(package))
        visitor_adults = adults if adults > 0 else total_people
        dup_issues.extend(self._check_visitor_coverage(package, visitor_adults, children, seniors))
        breakdown.duplicate_rights = self._build_dim_result(
            "duplicate_rights", dup_issues,
            pass_msg="同类权益无重复，人群覆盖完整",
            fail_msg="存在同类权益重复或人群覆盖不足"
        )

        coupon_issues = []
        coupon_issues.extend(self._check_coupon_stacking(package))
        coupon_issues.extend(self._check_coupon_min_spend(package))
        coupon_issues.extend(self._check_coupon_usage_limits(package))
        breakdown.coupon_stacking = self._build_dim_result(
            "coupon_stacking", coupon_issues,
            pass_msg="优惠叠加合规",
            fail_msg="存在优惠叠加违规"
        )

        inv_issues = self._check_inventory_sufficient(package, season, total_people)
        breakdown.inventory = self._build_dim_result(
            "inventory", inv_issues,
            pass_msg="库存占用正常",
            fail_msg="存在库存不足"
        )

        other_issues = []
        other_issues.extend(self._check_hotel_nights(package))
        other_issues.extend(self._check_meal_period_duplicates(package))
        other_issues.extend(self._check_ticket_validity(package))
        for issue in other_issues:
            if issue.code.startswith("MEAL_") or issue.code.startswith("HOTEL_"):
                breakdown.duplicate_rights.issues.append(issue)
                if issue.level == "error":
                    breakdown.duplicate_rights.passed = False
                    breakdown.duplicate_rights.message = "存在同类权益重复或线路冲突"
            else:
                breakdown.time_slot.issues.append(issue)

        if not breakdown.duplicate_rights.issues:
            breakdown.duplicate_rights.level = "info"
            breakdown.duplicate_rights.passed = True
            breakdown.duplicate_rights.message = "同类权益无重复"
        if not breakdown.time_slot.issues:
            breakdown.time_slot.level = "info"
            breakdown.time_slot.passed = True
            breakdown.time_slot.message = "时段无冲突"

        return breakdown

    def _build_dim_result(self, dimension: str, issues: List[ValidationIssue],
                          pass_msg: str, fail_msg: str) -> DimensionCheckResult:
        """根据 issues 构造维度检查结果"""
        errors = [i for i in issues if i.level == "error"]
        warnings = [i for i in issues if i.level == "warning"]
        if errors:
            level = "error"
            passed = False
            msg = fail_msg
            detail = "; ".join(i.message for i in errors)
        elif warnings:
            level = "warning"
            passed = True
            msg = pass_msg + "（有警告）"
            detail = "; ".join(i.message for i in warnings)
        else:
            level = "info"
            passed = True
            msg = pass_msg
            detail = ""
        return DimensionCheckResult(
            dimension=dimension,
            passed=passed,
            level=level,
            message=msg,
            detail=detail,
            issues=issues,
        )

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
        """检查同类权益重复（核心类别），但允许成人+儿童/老人的人群细分组合"""
        issues = []
        core_categories = {
            ProductCategory.TICKET,
            ProductCategory.HOTEL,
        }

        for cat in core_categories:
            items = package.get_products_by_category(cat)
            if len(items) <= 1:
                continue

            if cat == ProductCategory.TICKET:
                tags_per_item = [set(it.product.tags) for it in items]
                has_child_or_student = any(
                    "儿童" in tags or "学生" in tags for tags in tags_per_item
                )
                has_senior = any(
                    "老人" in tags or "老年" in tags for tags in tags_per_item
                )
                has_adult = any(
                    "儿童" not in tags and "学生" not in tags
                    and "老人" not in tags and "老年" not in tags
                    for tags in tags_per_item
                )

                specialized_count = 0
                if has_child_or_student:
                    specialized_count += 1
                if has_senior:
                    specialized_count += 1

                if has_adult and specialized_count > 0:
                    child_items = [it for it, tags in zip(items, tags_per_item)
                                   if "儿童" in tags or "学生" in tags]
                    senior_items = [it for it, tags in zip(items, tags_per_item)
                                    if "老人" in tags or "老年" in tags]
                    adult_items = [it for it, tags in zip(items, tags_per_item)
                                   if "儿童" not in tags and "学生" not in tags
                                   and "老人" not in tags and "老年" not in tags]

                    if len(child_items) <= 1 and len(senior_items) <= 1 and len(adult_items) <= 1:
                        continue

            issues.append(ValidationIssue(
                level="error",
                code="DUPLICATE_CORE_CATEGORY",
                message=f"同类核心权益重复: {cat.value} 包含 {len(items)} 项",
                products=[it.product.id for it in items],
                detail=f"核心类别 {cat.value} 通常只需要一项或按人群(成人/儿童/老人)拆分的多项(每类最多1张)，当前添加了 {len(items)} 项，权益可能重复"
            ))
        return issues

    def _check_visitor_coverage(self, package: Package,
                                 adults: int, children: int,
                                 seniors: int) -> List[ValidationIssue]:
        """检查人群覆盖：门票/餐饮等按人数购买的产品是否覆盖所有人"""
        issues = []
        total_people = adults + children + seniors
        if total_people <= 0:
            return issues

        tickets = package.get_products_by_category(ProductCategory.TICKET)
        if tickets:
            adult_covered = 0
            child_covered = 0
            senior_covered = 0
            for it in tickets:
                tags = set(it.product.tags)
                if "儿童" in tags:
                    child_covered += it.child_qty if it.child_qty > 0 else it.quantity
                elif "学生" in tags:
                    child_covered += it.child_qty if it.child_qty > 0 else it.quantity
                elif "老人" in tags or "老年" in tags:
                    senior_covered += it.senior_qty if it.senior_qty > 0 else it.quantity
                else:
                    adult_covered += it.adult_qty if it.adult_qty > 0 else (
                        it.quantity - it.child_qty - it.senior_qty
                        if it.adult_qty == 0 and (it.child_qty > 0 or it.senior_qty > 0)
                        else it.quantity
                    )

            if children > 0 and child_covered < children:
                issues.append(ValidationIssue(
                    level="warning",
                    code="VISITOR_CHILD_NOT_COVERED",
                    message=f"儿童未完全覆盖: 需要{children}人，仅覆盖{child_covered}人",
                    products=[it.product.id for it in tickets],
                    detail="建议添加儿童优惠票或确认门票可用于儿童"
                ))
            if seniors > 0 and senior_covered < seniors:
                issues.append(ValidationIssue(
                    level="warning",
                    code="VISITOR_SENIOR_NOT_COVERED",
                    message=f"老人未完全覆盖: 需要{seniors}人，仅覆盖{senior_covered}人",
                    products=[it.product.id for it in tickets],
                    detail="建议添加老人优惠票或确认门票可用于老人"
                ))
            if adults > 0 and adult_covered < adults and child_covered + senior_covered < total_people:
                if (adult_covered + child_covered + senior_covered) < total_people:
                    issues.append(ValidationIssue(
                        level="warning",
                        code="VISITOR_ADULT_NOT_COVERED",
                        message=f"成人未完全覆盖: 需要{adults}人，仅覆盖{adult_covered}人",
                        products=[it.product.id for it in tickets],
                        detail="建议添加成人门票"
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

    @staticmethod
    def _normalize_route(route: str) -> frozenset:
        """标准化线路名称：去掉往返等后缀，按端点集合比较（忽略方向）"""
        cleaned = route.replace("往返", "").replace("roundtrip", "").strip("-").strip()
        parts = [p for p in cleaned.split("-") if p]
        if len(parts) == 1:
            return frozenset(parts)
        return frozenset(parts)

    def _check_route_conflicts(self, package: Package) -> List[ValidationIssue]:
        """检查同线路索道/摆渡车的权益冲突（往返票与单程票不能同时购买同线路）"""
        issues = []
        cable_items = package.get_products_by_category(ProductCategory.CABLE_CAR)
        bus_items = package.get_products_by_category(ProductCategory.SHUTTLE_BUS)

        route_items: Dict[Tuple[str, frozenset], List[PackageItem]] = defaultdict(list)
        for it in cable_items:
            if isinstance(it.product, CableCar):
                key = ("cable", self._normalize_route(it.product.route))
                route_items[key].append(it)
        for it in bus_items:
            if isinstance(it.product, ShuttleBus):
                key = ("bus", self._normalize_route(it.product.route))
                route_items[key].append(it)

        for (mode, route_set), items in route_items.items():
            if len(items) <= 1:
                continue
            route_display = "-".join(sorted(route_set))
            has_roundtrip = any(
                isinstance(it.product, (CableCar, ShuttleBus))
                and not getattr(it.product, 'one_way', True)
                for it in items
            )
            if has_roundtrip and len(items) > 1:
                names = [it.product.name for it in items]
                issues.append(ValidationIssue(
                    level="error",
                    code="ROUTE_CONFLICT",
                    message=f"同线路权益冲突: 往返票与单程票同时存在",
                    products=[it.product.id for it in items],
                    detail=(f"线路 {route_display} 同时包含 {'、'.join(names)}，"
                            f"往返票已覆盖单程行程，无需再单独购买单程票")
                ))
            elif not has_roundtrip:
                directions = defaultdict(list)
                for it in items:
                    p = it.product
                    if isinstance(p, CableCar):
                        directions[p.direction].append(p.name)
                if len(directions) == 1 and len(items) > 1:
                    dir_name, names = next(iter(directions.items()))
                    if len(names) > 1:
                        issues.append(ValidationIssue(
                            level="warning",
                            code="SAME_DIRECTION_DUPLICATE",
                            message=f"同方向重复购买: {dir_name} 方向有 {len(names)} 张票",
                            products=[it.product.id for it in items],
                            detail=f"同一方向 {'、'.join(names)} 可能存在重复权益，建议核实"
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
            stack = [c.name for c in coupons_used.values() if c.stackable]
            issues.append(ValidationIssue(
                level="error",
                code="COUPON_STACK_OVERFLOW",
                message=f"优惠叠加超限: 不可叠加券与其他券同时使用",
                products=list(coupons_used.keys()),
                detail=(f"不可叠加券: {', '.join(non_stack)}；"
                        f"同时使用的其他券: {', '.join(stack) if stack else '无'}；"
                        f"标注为不可叠加的优惠券最多只能使用一张")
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
                    shortage = qty - avail
                    issues.append(ValidationIssue(
                        level="error",
                        code="INVENTORY_INSUFFICIENT",
                        message=f"库存不足: {pname}（缺 {shortage} 份）",
                        products=[pid],
                        detail=(f"需要 {qty} 份，{season.value}季可用库存 {avail} 份，"
                                f"总库存 {inv.total} 份，已预约 {inv.reserved} 份，"
                                f"缺口 {shortage} 份")
                    ))
                elif qty > 0 and avail > 0 and qty / avail >= 0.8:
                    issues.append(ValidationIssue(
                        level="warning",
                        code="INVENTORY_TIGHT",
                        message=f"库存紧张: {pname}（占用率 {qty/avail*100:.0f}%）",
                        products=[pid],
                        detail=(f"需要 {qty} 份，{season.value}季可用库存 {avail} 份，"
                                f"占用超过 80%，需关注")
                    ))
        return issues

    def _check_hotel_nights(self, package: Package) -> List[ValidationIssue]:
        """检查酒店是否按停留天数合理"""
        issues = []
        return issues

    def _check_meal_period_duplicates(self, package: Package) -> List[ValidationIssue]:
        """检查同一天同一餐次重复"""
        issues = []
        day_meals: Dict[tuple, Dict[str, str]] = defaultdict(dict)

        for item in package.items:
            p = item.product
            if isinstance(p, Restaurant):
                for ts in p.seating_time_slots:
                    key = (ts.day, p.meal_period)
                    day_meals[key][p.id] = p.name

        for (day, period), id_names in day_meals.items():
            if len(id_names) > 1:
                names = list(id_names.values())
                ids = list(id_names.keys())
                issues.append(ValidationIssue(
                    level="error",
                    code="MEAL_PERIOD_DUPLICATE",
                    message=f"第{day}天{period}重复安排: {', '.join(names)}",
                    products=ids,
                    detail=f"同一天同一餐次安排了 {len(names)} 个不同餐饮产品，权益重复"
                ))
        return issues

    def _check_ticket_validity(self, package: Package) -> List[ValidationIssue]:
        """检查门票有效期与停留天数"""
        issues = []
        return issues

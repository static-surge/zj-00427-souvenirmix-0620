import json
import os
import copy
import pytest
from datetime import time
from pathlib import Path

from scenic_package.models import (
    ProductCategory, VisitorProfile, Season,
    Ticket, CableCar, ShuttleBus, Hotel, Restaurant,
    Performance, Merchandise, Coupon, InventoryItem,
    Visitor, Scenario, TimeSlot, BaseProduct,
    Package, PackageItem, ValidationIssue,
    PackageValidationBreakdown, DimensionCheckResult,
)
from scenic_package.data_loader import (
    ScenicDataStore, load_json_file, load_scenario,
    load_tickets, load_cable_cars, load_shuttle_buses,
    load_hotels, load_restaurants, load_performances,
    load_merchandise, load_coupons, load_inventory,
    InvalidFileError, SchemaValidationError, DataLoadError,
)
from scenic_package.composer import PackageComposer
from scenic_package.validator import ConstraintValidator
from scenic_package.calculator import ProfitCalculator
from scenic_package.report import ReportGenerator, PackageReport

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
SCENARIO_PATH = os.path.join(DATA_DIR, "scenarios", "family_2days.json")
CHILD_TAG = "\u513f\u7ae5"


@pytest.fixture
def data_store():
    ds = ScenicDataStore(DATA_DIR)
    successes, errors = ds.load_all()
    assert errors == [], f"Data load errors: {errors}"
    return ds


@pytest.fixture
def family_scenario():
    return load_scenario(SCENARIO_PATH)


class TestFamily2DayFullPipeline:

    def test_load_all_products_and_inventory(self, data_store):
        assert len(data_store.tickets) >= 3
        assert len(data_store.cable_cars) >= 2
        assert len(data_store.shuttle_buses) >= 1
        assert len(data_store.hotels) >= 2
        assert len(data_store.restaurants) >= 2
        assert len(data_store.performances) >= 2
        assert len(data_store.merchandise) >= 1
        assert len(data_store.coupons) >= 2
        assert len(data_store.inventory) >= 10
        child_ts = [t for t in data_store.tickets if CHILD_TAG in t.tags]
        assert len(child_ts) >= 1
        family_hotels = [h for h in data_store.hotels
                         if VisitorProfile.FAMILY in h.suitable_profiles
                         or not h.suitable_profiles]
        assert len(family_hotels) >= 1

    def test_load_family_scenario(self, family_scenario):
        assert family_scenario.visitor.profile == VisitorProfile.FAMILY
        assert family_scenario.visitor.adults == 2
        assert family_scenario.visitor.children == 1
        assert family_scenario.visitor.total_people == 3
        assert family_scenario.stay_days == 2
        assert family_scenario.season == Season.PEAK
        assert family_scenario.budget_min == 1800
        assert family_scenario.budget_max == 3500

    def test_compose_valid_packages(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, invalid = composer.compose(family_scenario)
        assert len(valid) >= 1
        for pkg in valid:
            assert pkg.is_valid is True
            assert pkg.score > 0
            assert pkg.total_price > 0
            assert pkg.total_discounted > 0
            cats = {item.product.category for item in pkg.items}
            assert ProductCategory.TICKET in cats
            if family_scenario.stay_days >= 2:
                hotel_items = pkg.get_products_by_category(ProductCategory.HOTEL)
                assert len(hotel_items) >= 1
            assert family_scenario.budget_min <= pkg.total_discounted <= family_scenario.budget_max

    def test_inventory_deduction_via_snapshot(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        snapshot = composer._snapshot_inventory(family_scenario.season)
        valid, _ = composer.compose(family_scenario)
        assert len(valid) >= 1
        for pkg in valid:
            composer._deduct_inventory_snapshot(pkg, snapshot)
        some_product_deducted = any(
            snapshot[pid] < composer._snapshot_inventory(family_scenario.season)[pid]
            for pid in snapshot
            if pid in composer._snapshot_inventory(family_scenario.season)
        )
        assert some_product_deducted

    def test_coupon_application_and_discount(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, _ = composer.compose(family_scenario)
        any_coupon_applied = False
        for pkg in valid:
            for item in pkg.items:
                if item.applied_coupon is not None:
                    any_coupon_applied = True
                    c = item.applied_coupon
                    assert c.discount_type in ("amount", "percent")
                    assert item.discounted_price <= item.subtotal
                    assert item.savings >= 0
                    break
            if any_coupon_applied:
                break
        for pkg in valid:
            assert pkg.total_savings >= 0
            assert pkg.total_discounted <= pkg.total_price

    def test_profit_calculation(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, invalid = composer.compose(family_scenario)
        calculator = ProfitCalculator(data_store)
        for pkg in valid + invalid:
            if not pkg.validation_breakdown:
                pkg.validation_breakdown = PackageValidationBreakdown()
            calculator.populate_revenue_dimension(pkg, family_scenario, pkg.validation_breakdown)
        for pkg in valid:
            assert pkg.profit_comparison is not None
            pc = pkg.profit_comparison
            assert pc.package_price > 0
            assert pc.ticket_only_price > 0
        benchmark = calculator.calculate_benchmark(family_scenario, valid)
        assert benchmark.avg_ticket_only_price > 0
        inventory_impacts = calculator.calculate_inventory_impact(valid, family_scenario)
        assert len(inventory_impacts) >= 1
        for imp in inventory_impacts:
            assert imp.before_available >= 0
            assert imp.reserved >= 0
            assert imp.after_available <= imp.before_available

    def test_invalid_packages_have_reasons(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, invalid = composer.compose(family_scenario)
        for pkg in invalid:
            assert pkg.is_valid is False
            error_issues = [i for i in pkg.issues if i.level == "error"]
            assert len(error_issues) >= 1
            for issue in error_issues:
                assert issue.code
                assert issue.message

    def test_validation_breakdown_dimensions(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, invalid = composer.compose(family_scenario)
        all_packages = valid + invalid
        assert len(all_packages) >= 1
        for pkg in all_packages:
            bd = pkg.validation_breakdown
            assert bd is not None
            dims = bd.get_all_dimensions()
            assert len(dims) == 5
            dim_names = [d.dimension for d in dims]
            assert dim_names == ["inventory", "time_slot", "duplicate_rights", "coupon_stacking", "revenue"]
            for dim in dims:
                assert isinstance(dim.passed, bool)
                assert dim.level in ("info", "warning", "error")

    def test_full_report_generation(self, data_store, family_scenario):
        composer = PackageComposer(data_store)
        valid, invalid = composer.compose(family_scenario)
        calculator = ProfitCalculator(data_store)
        validation_breakdowns = {}
        profit_comparisons = {}
        for pkg in valid + invalid:
            if not pkg.validation_breakdown:
                pkg.validation_breakdown = PackageValidationBreakdown()
            calculator.populate_revenue_dimension(pkg, family_scenario, pkg.validation_breakdown)
            validation_breakdowns[pkg.id] = pkg.validation_breakdown
            if pkg.profit_comparison:
                profit_comparisons[pkg.id] = pkg.profit_comparison
        benchmark = calculator.calculate_benchmark(family_scenario, valid)
        inventory_impacts = calculator.calculate_inventory_impact(valid, family_scenario)
        report = PackageReport(
            scenario=family_scenario,
            recommendations=valid,
            invalid_attempts=invalid,
            inventory_impacts=inventory_impacts,
            benchmark=benchmark,
            validation_breakdowns=validation_breakdowns,
            profit_comparisons=profit_comparisons,
        )
        reporter = ReportGenerator(use_color=False)
        text = reporter.render_text(report)
        assert len(text) > 0
        json_str = reporter.render_json(report)
        json_data = json.loads(json_str)
        assert "scenario" in json_data
        assert "recommendations" in json_data
        assert len(json_data["recommendations"]) >= 1


class TestInventoryInsufficient:

    def _make_low_inventory_store(self):
        ds = ScenicDataStore("")
        ds.tickets = [
            Ticket(id="T001", name="adult", category=ProductCategory.TICKET,
                   price=180, cost=45, tags=["core"],
                   suitable_profiles=[VisitorProfile.FAMILY], valid_days=2),
            Ticket(id="T002", name="child", category=ProductCategory.TICKET,
                   price=80, cost=20, tags=["discount", CHILD_TAG],
                   suitable_profiles=[VisitorProfile.FAMILY], valid_days=1),
        ]
        ds.cable_cars = [
            CableCar(id="C001", name="cable", category=ProductCategory.CABLE_CAR,
                     price=80, cost=25, route="A-B", direction="up",
                     one_way=True, suitable_profiles=[VisitorProfile.FAMILY]),
        ]
        ds.hotels = [
            Hotel(id="H001", name="hotel", category=ProductCategory.HOTEL,
                  price=680, cost=260, tags=["family"],
                  suitable_profiles=[VisitorProfile.FAMILY], capacity=4),
        ]
        ds.restaurants = [
            Restaurant(id="R001", name="lunch", category=ProductCategory.RESTAURANT,
                       price=68, cost=22, tags=["lunch"],
                       suitable_profiles=[VisitorProfile.FAMILY],
                       cuisine_type="local", meal_period="lunch"),
            Restaurant(id="R002", name="child_meal", category=ProductCategory.RESTAURANT,
                       price=48, cost=15, tags=["lunch", CHILD_TAG],
                       suitable_profiles=[VisitorProfile.FAMILY],
                       cuisine_type="child", meal_period="lunch"),
        ]
        ds.shuttle_buses = []
        ds.performances = []
        ds.merchandise = []
        ds.coupons = []
        ds.inventory = {
            "T001": InventoryItem(product_id="T001", total=2, reserved=1, peak_allocation=0.7, offpeak_allocation=0.3),
            "T002": InventoryItem(product_id="T002", total=1, reserved=1, peak_allocation=0.6, offpeak_allocation=0.4),
            "H001": InventoryItem(product_id="H001", total=5, reserved=0, peak_allocation=0.5, offpeak_allocation=0.5),
            "R001": InventoryItem(product_id="R001", total=3, reserved=2, peak_allocation=0.6, offpeak_allocation=0.4),
            "R002": InventoryItem(product_id="R002", total=2, reserved=2, peak_allocation=0.5, offpeak_allocation=0.5),
        }
        return ds

    def test_validator_catches_insufficient_inventory(self):
        ds = self._make_low_inventory_store()
        validator = ConstraintValidator(inventory_store=ds)
        pkg = Package(id="test_low_inv")
        pkg.items.append(PackageItem(product=ds.tickets[0], quantity=2, adult_qty=2))
        pkg.items.append(PackageItem(product=ds.tickets[1], quantity=1, child_qty=1))
        pkg.items.append(PackageItem(product=ds.hotels[0], quantity=1))
        pkg.items.append(PackageItem(product=ds.restaurants[0], quantity=3, adult_qty=2, child_qty=1))
        pkg.items.append(PackageItem(product=ds.restaurants[1], quantity=1, child_qty=1))
        scenario = Scenario(
            name="test", description="test",
            visitor=Visitor(profile=VisitorProfile.FAMILY, adults=2, children=1),
            stay_days=2, budget_min=1000, budget_max=3000,
            season=Season.PEAK, date="2026-07-01",
        )
        breakdown = validator.validate_with_breakdown(
            pkg, scenario.season, scenario.visitor.total_people,
            adults=scenario.visitor.adults, children=scenario.visitor.children,
        )
        assert not breakdown.inventory.passed
        inv_issues = [i for i in breakdown.inventory.issues if i.level == "error"]
        assert len(inv_issues) >= 1
        codes = {i.code for i in inv_issues}
        assert "INVENTORY_INSUFFICIENT" in codes

    def test_composer_rejects_low_inventory_packages(self):
        ds = self._make_low_inventory_store()
        scenario = Scenario(
            name="low_inv_test", description="test",
            visitor=Visitor(profile=VisitorProfile.FAMILY, adults=2, children=1),
            stay_days=2, budget_min=500, budget_max=5000,
            season=Season.PEAK, date="2026-07-01",
        )
        composer = PackageComposer(ds)
        valid, invalid = composer.compose(scenario)
        for pkg in valid:
            for item in pkg.items:
                pid = item.product.id
                if pid in ds.inventory:
                    inv = ds.inventory[pid]
                    avail = inv.peak_available if scenario.season == Season.PEAK else inv.available
                    assert item.quantity <= avail


class TestCouponStackingOverflow:

    def test_non_stackable_plus_other_triggers_error(self):
        pkg = Package(id="test_coupon")
        product = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET,
                         price=500, cost=100, tags=["core"],
                         suitable_profiles=[VisitorProfile.FAMILY])
        c1 = Coupon(id="NS001", name="ns1", category=ProductCategory.COUPON,
                    price=0, cost=0, tags=["d"], suitable_profiles=[VisitorProfile.FAMILY],
                    discount_type="amount", discount_value=50,
                    min_spend=200, max_usage_count=1, stackable=False)
        c2 = Coupon(id="NS002", name="ns2", category=ProductCategory.COUPON,
                    price=0, cost=0, tags=["d"], suitable_profiles=[VisitorProfile.FAMILY],
                    discount_type="amount", discount_value=60,
                    min_spend=200, max_usage_count=1, stackable=False)
        pkg.items.append(PackageItem(product=product, quantity=3, adult_qty=2, child_qty=1, applied_coupon=c1))
        rest = Restaurant(id="R001", name="lunch", category=ProductCategory.RESTAURANT,
                          price=200, cost=60, tags=["lunch"], suitable_profiles=[VisitorProfile.FAMILY],
                          cuisine_type="local", meal_period="lunch")
        pkg.items.append(PackageItem(product=rest, quantity=1, adult_qty=1, applied_coupon=c2))
        validator = ConstraintValidator()
        issues = validator._check_coupon_stacking(pkg)
        error_codes = [i.code for i in issues if i.level == "error"]
        assert "COUPON_STACK_OVERFLOW" in error_codes

    def test_more_than_3_coupons_triggers_error(self):
        pkg = Package(id="test_too_many")
        product = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET,
                         price=500, cost=100, tags=["core"], suitable_profiles=[VisitorProfile.FAMILY])
        coupons = [Coupon(id=f"C{i:03d}", name=f"c{i}", category=ProductCategory.COUPON,
                          price=0, cost=0, tags=["d"], suitable_profiles=[VisitorProfile.FAMILY],
                          discount_type="amount", discount_value=10,
                          min_spend=0, max_usage_count=1, stackable=False) for i in range(5)]
        pkg.items.append(PackageItem(product=product, quantity=1, applied_coupon=coupons[0]))
        pkg.items.append(PackageItem(product=Restaurant(id="R001", name="lunch", category=ProductCategory.RESTAURANT,
                          price=200, cost=60, tags=["lunch"], suitable_profiles=[VisitorProfile.FAMILY],
                          cuisine_type="local", meal_period="lunch"), quantity=1, applied_coupon=coupons[1]))
        pkg.items.append(PackageItem(product=Hotel(id="H001", name="hotel", category=ProductCategory.HOTEL,
                          price=600, cost=200, tags=["stay"], suitable_profiles=[VisitorProfile.FAMILY]), quantity=1, applied_coupon=coupons[2]))
        pkg.items.append(PackageItem(product=Performance(id="P001", name="show", category=ProductCategory.PERFORMANCE,
                          price=300, cost=80, tags=["show"], suitable_profiles=[VisitorProfile.FAMILY], venue="hall"), quantity=1, applied_coupon=coupons[3]))
        pkg.items.append(PackageItem(product=Merchandise(id="M001", name="gift", category=ProductCategory.MERCHANDISE,
                          price=150, cost=40, tags=["gift"], suitable_profiles=[VisitorProfile.FAMILY], type="souvenir"), quantity=1, applied_coupon=coupons[4]))
        validator = ConstraintValidator()
        issues = validator._check_coupon_stacking(pkg)
        error_codes = [i.code for i in issues if i.level == "error"]
        assert "COUPON_TOO_MANY" in error_codes

    def test_valid_single_coupon_no_error(self):
        pkg = Package(id="test_ok")
        product = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET,
                         price=500, cost=100, tags=["core"], suitable_profiles=[VisitorProfile.FAMILY])
        c = Coupon(id="C001", name="c1", category=ProductCategory.COUPON,
                   price=0, cost=0, tags=["d"], suitable_profiles=[VisitorProfile.FAMILY],
                   discount_type="amount", discount_value=50,
                   min_spend=200, max_usage_count=1, stackable=False)
        pkg.items.append(PackageItem(product=product, quantity=1, applied_coupon=c))
        validator = ConstraintValidator()
        issues = validator._check_coupon_stacking(pkg)
        error_codes = [i.code for i in issues if i.level == "error"]
        assert "COUPON_STACK_OVERFLOW" not in error_codes
        assert "COUPON_TOO_MANY" not in error_codes

    def test_coupon_min_spend_violation(self):
        pkg = Package(id="test_min_spend")
        product = Restaurant(id="R001", name="meal", category=ProductCategory.RESTAURANT,
                             price=100, cost=30, tags=["lunch"], suitable_profiles=[VisitorProfile.FAMILY],
                             cuisine_type="simple", meal_period="lunch")
        coupon = Coupon(id="CO001", name="min200", category=ProductCategory.COUPON,
                        price=0, cost=0, tags=["d"], suitable_profiles=[VisitorProfile.FAMILY],
                        discount_type="amount", discount_value=30,
                        min_spend=200, max_usage_count=1, stackable=False)
        pkg.items.append(PackageItem(product=product, quantity=1, adult_qty=1, applied_coupon=coupon))
        validator = ConstraintValidator()
        issues = validator._check_coupon_min_spend(pkg)
        error_codes = [i.code for i in issues if i.level == "error"]
        assert "COUPON_MIN_SPEND" in error_codes


class TestTimeSlotConflict:

    def test_overlapping_time_slots_detected(self):
        pkg = Package(id="test_conflict")
        cc1 = CableCar(id="C001", name="cable_up", category=ProductCategory.CABLE_CAR,
                       price=80, cost=25, route="A-B", direction="up", one_way=True,
                       time_slots=[TimeSlot(day=1, start=time(9, 0), end=time(9, 30))])
        cc2 = Performance(id="P001", name="show", category=ProductCategory.PERFORMANCE,
                          price=268, cost=95, venue="hall",
                          schedule=[TimeSlot(day=1, start=time(9, 15), end=time(10, 0))])
        pkg.items.append(PackageItem(product=cc1, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=cc2, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_time_slot_conflicts(pkg)
        time_conflicts = [i for i in issues if i.code == "TIME_CONFLICT"]
        assert len(time_conflicts) >= 1
        for tc in time_conflicts:
            assert tc.level == "error"

    def test_no_conflict_different_days(self):
        pkg = Package(id="test_no_conflict")
        cc1 = CableCar(id="C001", name="cable", category=ProductCategory.CABLE_CAR,
                       price=80, cost=25, route="A-B", direction="up", one_way=True,
                       time_slots=[TimeSlot(day=1, start=time(9, 0), end=time(9, 30))])
        cc2 = Performance(id="P001", name="show", category=ProductCategory.PERFORMANCE,
                          price=268, cost=95, venue="hall",
                          schedule=[TimeSlot(day=2, start=time(9, 0), end=time(9, 30))])
        pkg.items.append(PackageItem(product=cc1, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=cc2, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_time_slot_conflicts(pkg)
        assert len(issues) == 0

    def test_no_conflict_different_times_same_day(self):
        pkg = Package(id="test_no_conflict2")
        cc1 = CableCar(id="C001", name="cable", category=ProductCategory.CABLE_CAR,
                       price=80, cost=25, route="A-B", direction="up", one_way=True,
                       time_slots=[TimeSlot(day=1, start=time(9, 0), end=time(9, 30))])
        cc2 = Performance(id="P001", name="show", category=ProductCategory.PERFORMANCE,
                          price=268, cost=95, venue="hall",
                          schedule=[TimeSlot(day=1, start=time(10, 0), end=time(11, 0))])
        pkg.items.append(PackageItem(product=cc1, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=cc2, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_time_slot_conflicts(pkg)
        assert len(issues) == 0

    def test_restaurant_same_day_same_meal_period_conflict(self):
        pkg = Package(id="test_meal_conflict")
        r1 = Restaurant(id="R001", name="lunch1", category=ProductCategory.RESTAURANT,
                        price=68, cost=22, tags=["lunch"], cuisine_type="local", meal_period="lunch",
                        seating_time_slots=[TimeSlot(day=1, start=time(11, 30), end=time(12, 30))])
        r2 = Restaurant(id="R002", name="lunch2", category=ProductCategory.RESTAURANT,
                        price=128, cost=45, tags=["lunch"], cuisine_type="buffet", meal_period="lunch",
                        seating_time_slots=[TimeSlot(day=1, start=time(12, 0), end=time(13, 0))])
        pkg.items.append(PackageItem(product=r1, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=r2, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_meal_period_duplicates(pkg)
        meal_dup = [i for i in issues if i.code == "MEAL_PERIOD_DUPLICATE"]
        assert len(meal_dup) >= 1

    def test_route_conflict_roundtrip_vs_oneway(self):
        pkg = Package(id="test_route_conflict")
        cc_round = CableCar(id="C001", name="roundtrip", category=ProductCategory.CABLE_CAR,
                            price=120, cost=40, route="A-B-roundtrip",
                            direction="roundtrip", one_way=False, suitable_profiles=[VisitorProfile.FAMILY])
        cc_up = CableCar(id="C002", name="oneway_up", category=ProductCategory.CABLE_CAR,
                         price=80, cost=25, route="A-B",
                         direction="up", one_way=True, suitable_profiles=[VisitorProfile.FAMILY])
        pkg.items.append(PackageItem(product=cc_round, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=cc_up, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_route_conflicts(pkg)
        route_conflicts = [i for i in issues if i.code == "ROUTE_CONFLICT"]
        assert len(route_conflicts) >= 1


class TestInvalidInputFiles:

    def test_nonexistent_file(self, tmp_path):
        with pytest.raises(InvalidFileError, match="\u6587\u4ef6\u4e0d\u5b58\u5728"):
            load_json_file(str(tmp_path / "no_such_file.json"))

    def test_empty_file(self, tmp_path):
        fp = tmp_path / "empty.json"
        fp.write_text("")
        with pytest.raises(InvalidFileError, match="\u6587\u4ef6\u4e3a\u7a7a"):
            load_json_file(str(fp))

    def test_non_json_extension(self, tmp_path):
        fp = tmp_path / "data.txt"
        fp.write_text('{"key": "value"}')
        with pytest.raises(InvalidFileError, match="\u4e0d\u662fJSON\u6587\u4ef6"):
            load_json_file(str(fp))

    def test_malformed_json(self, tmp_path):
        fp = tmp_path / "bad.json"
        fp.write_text("{invalid json content}", encoding="utf-8")
        with pytest.raises(InvalidFileError, match="JSON\u89e3\u6790\u9519\u8bef"):
            load_json_file(str(fp))

    def test_non_dict_root(self, tmp_path):
        fp = tmp_path / "array.json"
        fp.write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(InvalidFileError, match="JSON\u6839\u8282\u70b9\u5fc5\u987b\u662f\u5bf9\u8c61"):
            load_json_file(str(fp))

    def test_missing_required_fields_ticket(self, tmp_path):
        data = {"items": [{"id": "T001"}]}
        with pytest.raises(SchemaValidationError, match="\u7f3a\u5c11\u5fc5\u586b\u5b57\u6bb5"):
            load_tickets(data)

    def test_invalid_time_format(self, tmp_path):
        data = {"items": [{"id": "C001", "name": "cable", "price": 80, "cost": 25, "route": "A-B", "time_slots": [{"day": 1, "start": "9am", "end": "10am"}]}]}
        with pytest.raises(SchemaValidationError, match="\u65e0\u6548\u7684\u65f6\u95f4\u683c\u5f0f"):
            load_cable_cars(data)

    def test_invalid_time_slot_range(self, tmp_path):
        data = {"items": [{"id": "C001", "name": "cable", "price": 80, "cost": 25, "route": "A-B", "time_slots": [{"day": 1, "start": "10:00", "end": "09:00"}]}]}
        with pytest.raises(SchemaValidationError, match="\u65e0\u6548\u7684\u65f6\u95f4\u6bb5"):
            load_cable_cars(data)

    def test_invalid_visitor_profile(self, tmp_path):
        scenario_data = {"name": "test", "description": "test", "visitor": {"profile": "nonexistent", "adults": 2}, "stay_days": 2, "budget_min": 1000, "budget_max": 3000, "season": "peak", "date": "2026-07-01"}
        fp = tmp_path / "bad_scenario.json"
        fp.write_text(json.dumps(scenario_data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(SchemaValidationError):
            load_scenario(str(fp))

    def test_invalid_season(self, tmp_path):
        scenario_data = {"name": "test", "description": "test", "visitor": {"profile": "family", "adults": 2}, "stay_days": 2, "budget_min": 1000, "budget_max": 3000, "season": "summer", "date": "2026-07-01"}
        fp = tmp_path / "bad_season.json"
        fp.write_text(json.dumps(scenario_data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(SchemaValidationError):
            load_scenario(str(fp))

    def test_invalid_discount_type(self):
        data = {"items": [{"id": "CO001", "name": "bad", "price": 0, "cost": 0, "discount_type": "invalid_type", "discount_value": 30}]}
        with pytest.raises(SchemaValidationError, match="discount_type"):
            load_coupons(data)

    def test_negative_inventory_total(self):
        data = {"items": [{"product_id": "T001", "total": -5}]}
        with pytest.raises(SchemaValidationError, match="total"):
            load_inventory(data)

    def test_items_not_list(self):
        data = {"items": "not_a_list"}
        with pytest.raises(SchemaValidationError, match="\u5fc5\u987b\u662f\u5217\u8868"):
            load_tickets(data)

    def test_percent_discount_out_of_range(self):
        data = {"items": [{"id": "CO001", "name": "over", "price": 0, "cost": 0, "discount_type": "percent", "discount_value": 1.5}]}
        with pytest.raises(SchemaValidationError, match="percent"):
            load_coupons(data)

    def test_negative_amount_discount(self):
        data = {"items": [{"id": "CO001", "name": "neg", "price": 0, "cost": 0, "discount_type": "amount", "discount_value": -10}]}
        with pytest.raises(SchemaValidationError, match="amount"):
            load_coupons(data)

    def test_oversized_file(self, tmp_path):
        fp = tmp_path / "big.json"
        fp.write_text('{"a":1}', encoding="utf-8")
        import unittest.mock
        real_result = fp.stat()
        with unittest.mock.patch.object(Path, "stat") as mock_stat:
            mock_stat.return_value = unittest.mock.MagicMock(
                st_size=60 * 1024 * 1024,
                st_mode=real_result.st_mode,
            )
            with pytest.raises(InvalidFileError, match="\u6587\u4ef6\u8fc7\u5927"):
                load_json_file(str(fp))


class TestDuplicateRightsAndVisitorCoverage:

    def test_duplicate_core_category_ticket(self):
        pkg = Package(id="test_dup")
        t1 = Ticket(id="T001", name="adultA", category=ProductCategory.TICKET, price=180, cost=45, tags=["core"])
        t2 = Ticket(id="T002", name="adultB", category=ProductCategory.TICKET, price=150, cost=40, tags=["core"])
        pkg.items.append(PackageItem(product=t1, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=t2, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_duplicate_categories(pkg)
        dup_issues = [i for i in issues if i.code == "DUPLICATE_CORE_CATEGORY"]
        assert len(dup_issues) >= 1

    def test_adult_plus_child_ticket_allowed(self):
        pkg = Package(id="test_family_tickets")
        adult_t = Ticket(id="T001", name="adult", category=ProductCategory.TICKET, price=180, cost=45, tags=["core"])
        child_t = Ticket(id="T002", name="child", category=ProductCategory.TICKET, price=80, cost=20, tags=["discount", CHILD_TAG])
        pkg.items.append(PackageItem(product=adult_t, quantity=2, adult_qty=2))
        pkg.items.append(PackageItem(product=child_t, quantity=1, child_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_duplicate_categories(pkg)
        dup_issues = [i for i in issues if i.code == "DUPLICATE_CORE_CATEGORY"]
        assert len(dup_issues) == 0

    def test_same_product_added_twice(self):
        pkg = Package(id="test_same_twice")
        t = Ticket(id="T001", name="adult", category=ProductCategory.TICKET, price=180, cost=45, tags=["core"])
        pkg.items.append(PackageItem(product=t, quantity=1, adult_qty=1))
        pkg.items.append(PackageItem(product=t, quantity=1, adult_qty=1))
        validator = ConstraintValidator()
        issues = validator._check_duplicate_same_type(pkg)
        dup = [i for i in issues if i.code == "DUPLICATE_SAME_PRODUCT"]
        assert len(dup) >= 1

    def test_child_not_covered_warning(self):
        pkg = Package(id="test_no_child")
        adult_t = Ticket(id="T001", name="adult", category=ProductCategory.TICKET, price=180, cost=45, tags=["core"])
        pkg.items.append(PackageItem(product=adult_t, quantity=2, adult_qty=2))
        validator = ConstraintValidator()
        issues = validator._check_visitor_coverage(pkg, adults=2, children=1, seniors=0)
        child_warnings = [i for i in issues if i.code == "VISITOR_CHILD_NOT_COVERED"]
        assert len(child_warnings) >= 1


class TestModelIntegrity:

    def test_time_slot_overlap(self):
        ts1 = TimeSlot(day=1, start=time(9, 0), end=time(10, 0))
        ts2 = TimeSlot(day=1, start=time(9, 30), end=time(10, 30))
        assert ts1.overlaps(ts2) is True

    def test_time_slot_no_overlap_different_day(self):
        ts1 = TimeSlot(day=1, start=time(9, 0), end=time(10, 0))
        ts2 = TimeSlot(day=2, start=time(9, 0), end=time(10, 0))
        assert ts1.overlaps(ts2) is False

    def test_time_slot_no_overlap_adjacent(self):
        ts1 = TimeSlot(day=1, start=time(9, 0), end=time(10, 0))
        ts2 = TimeSlot(day=1, start=time(10, 0), end=time(11, 0))
        assert ts1.overlaps(ts2) is False

    def test_inventory_reserve_release(self):
        inv = InventoryItem(product_id="T001", total=10, reserved=0)
        assert inv.available == 10
        assert inv.reserve(3) is True
        assert inv.available == 7
        assert inv.reserve(8) is False
        assert inv.available == 7
        inv.release(2)
        assert inv.available == 9
        inv.release(5)
        assert inv.reserved == 0

    def test_package_item_discount_calculation_amount(self):
        t = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET, price=200, cost=50, tags=["core"])
        c = Coupon(id="CO001", name="off50", category=ProductCategory.COUPON, price=0, cost=0, tags=["d"], discount_type="amount", discount_value=50, min_spend=0, max_usage_count=1, stackable=False)
        item = PackageItem(product=t, quantity=2, applied_coupon=c)
        assert item.subtotal == 400
        assert item.discounted_price == 350
        assert item.savings == 50

    def test_package_item_discount_calculation_percent(self):
        t = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET, price=200, cost=50, tags=["core"])
        c = Coupon(id="CO001", name="pct10", category=ProductCategory.COUPON, price=0, cost=0, tags=["p"], discount_type="percent", discount_value=0.1, min_spend=0, max_usage_count=1, stackable=False)
        item = PackageItem(product=t, quantity=2, applied_coupon=c)
        assert item.subtotal == 400
        assert abs(item.discounted_price - 360.0) < 0.01
        assert abs(item.savings - 40.0) < 0.01

    def test_package_gross_margin(self):
        pkg = Package(id="test_margin")
        t = Ticket(id="T001", name="ticket", category=ProductCategory.TICKET, price=200, cost=50, tags=["core"])
        pkg.items.append(PackageItem(product=t, quantity=1))
        assert pkg.gross_profit == 150
        assert abs(pkg.gross_margin - 0.75) < 0.01

    def test_quantity_breakdown_display(self):
        item = PackageItem(product=Ticket(id="T001", name="t", category=ProductCategory.TICKET, price=180, cost=45), quantity=3, adult_qty=2, child_qty=1)
        bd = item.quantity_breakdown
        assert "2" in bd
        assert "1" in bd

    def test_validation_breakdown_all_passed(self):
        bd = PackageValidationBreakdown()
        assert bd.all_passed is True
        assert len(bd.get_failed_dimensions()) == 0
        bd.inventory.passed = False
        assert bd.all_passed is False
        assert len(bd.get_failed_dimensions()) == 1

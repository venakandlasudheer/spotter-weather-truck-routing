
from django.test import SimpleTestCase

from routing.views import risk_for


class TruckRiskModelTests(SimpleTestCase):

    def calculate_risk(self, wind, rain=0, snow=0, load=20000):
        weather = {
            "wind_mph": wind,
            "rain_in_hr": rain,
            "snow_in_hr": snow,
        }

        result = risk_for(weather, load)
        return str(result["level"]).lower().replace("_", " ").replace("-", " ")

    def test_wind_risk_thresholds(self):
        cases = [
            (10, "low"),
            (24.9, "low"),
            (25, "moderate"),
            (34.9, "moderate"),
            (35, "high"),
            (44.9, "high"),
            (45, "severe"),
            (54.9, "severe"),
            (55, "no travel"),
            (60, "no travel"),
        ]

        for wind, expected in cases:
            with self.subTest(wind=wind):
                self.assertEqual(
                    self.calculate_risk(wind),
                    expected
                )

    def test_heavy_load_with_high_wind(self):
        # Above 40,000 lb and wind 35–44 mph = Severe.
        self.assertEqual(
            self.calculate_risk(40, load=45000),
            "severe"
        )

    def test_load_boundary_at_40000_lb(self):
        # Exactly 40,000 lb does not trigger the >40,000 rule.
        self.assertEqual(
            self.calculate_risk(40, load=40000),
            "high"
        )

    def test_heavy_load_with_severe_wind(self):
        # Above 30,000 lb and wind 45–54 mph = No travel.
        self.assertEqual(
            self.calculate_risk(50, load=45000),
            "no travel"
        )

    def test_load_boundary_at_30000_lb(self):
        # Exactly 30,000 lb does not trigger the >30,000 rule.
        self.assertEqual(
            self.calculate_risk(50, load=30000),
            "severe"
        )

    def test_55_mph_is_no_travel_for_any_load(self):
        for load in [10000, 30000, 45000, 60000]:
            with self.subTest(load=load):
                self.assertEqual(
                    self.calculate_risk(55, load=load),
                    "no travel"
                )

    def test_rain_risk_thresholds(self):
        cases = [
            (0.05, "low"),
            (0.10, "moderate"),
            (0.25, "high"),
            (0.50, "severe"),
            (1.01, "no travel"),
        ]

        for rain, expected in cases:
            with self.subTest(rain=rain):
                self.assertEqual(
                    self.calculate_risk(0, rain=rain),
                    expected
                )

    def test_snow_risk_thresholds(self):
        cases = [
            (0.2, "low"),
            (0.5, "moderate"),
            (1.0, "high"),
            (2.0, "severe"),
            (3.1, "no travel"),
        ]

        for snow, expected in cases:
            with self.subTest(snow=snow):
                self.assertEqual(
                    self.calculate_risk(0, snow=snow),
                    expected
                )

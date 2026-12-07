import io
import re
import unittest
from unittest.mock import Mock

from PIL import Image

from tools.desktop_control import DesktopController


def png(color):
    image = Image.new("RGB", (32, 24), color)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


class DesktopControllerTests(unittest.TestCase):
    def setUp(self):
        self.before = png("white")
        self.after = png("black")
        self.current = {"png": self.before}
        self.driver = Mock()
        self.driver.size.return_value = (32, 24)
        self.analyzer = Mock(side_effect=lambda question, image, mode: {"analysis": "visible UI summary"})
        self.controller = DesktopController(
            capture=lambda: self.current["png"],
            analyzer=self.analyzer,
            driver_factory=lambda: self.driver,
        )

    def observation_id(self):
        result = self.controller.observe("Inspect screen")
        match = re.search(r"Observation ID: ([A-Za-z0-9_-]+)", result)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_click_is_bound_to_observation_and_returns_post_action_verification(self):
        observation_id = self.observation_id()
        self.driver.click.side_effect = lambda _x, _y: self.current.update(png=self.after)
        result = self.controller.click(observation_id, 10, 12, "A menu opens")
        self.driver.click.assert_called_once_with(10, 12)
        self.assertIn("ACTION SENT", result)
        self.assertIn("Visual verification:", result)
        self.assertIn("New observation ID:", result)
        self.assertIn("Post-action analysis", result)

    def test_changed_screen_blocks_stale_coordinate_action(self):
        observation_id = self.observation_id()
        self.current["png"] = self.after
        with self.assertRaisesRegex(RuntimeError, "screen changed"):
            self.controller.click(observation_id, 10, 12, "A menu opens")
        self.driver.click.assert_not_called()

    def test_new_observation_invalidates_previous_action_token(self):
        previous = self.observation_id()
        self.observation_id()
        with self.assertRaisesRegex(ValueError, "not found"):
            self.controller.click(previous, 10, 12, "A menu opens")
        self.driver.click.assert_not_called()

    def test_out_of_bounds_click_is_rejected(self):
        observation_id = self.observation_id()
        with self.assertRaisesRegex(ValueError, "outside"):
            self.controller.click(observation_id, 32, 24, "A menu opens")
        self.driver.click.assert_not_called()

    def test_unsafe_hotkeys_are_rejected(self):
        observation_id = self.observation_id()
        with self.assertRaisesRegex(ValueError, "allow-list"):
            self.controller.hotkey(observation_id, "alt+f4", "Close window")
        self.driver.hotkey.assert_not_called()

    def test_multiline_or_non_ascii_text_is_rejected(self):
        observation_id = self.observation_id()
        with self.assertRaisesRegex(ValueError, "printable ASCII"):
            self.controller.type_text(observation_id, "hello\nworld", "Search field", "Text appears")
        with self.assertRaisesRegex(ValueError, "printable ASCII"):
            self.controller.type_text(observation_id, "नमस्ते", "Search field", "Text appears")
        self.driver.write.assert_not_called()

    def test_sensitive_focus_fields_are_blocked(self):
        observation_id = self.observation_id()
        with self.assertRaisesRegex(ValueError, "password"):
            self.controller.type_text(observation_id, "not-a-real-secret", "Password", "Field filled")
        self.driver.write.assert_not_called()

    def test_failed_vision_does_not_issue_an_action_observation(self):
        controller = DesktopController(
            capture=lambda: self.before,
            analyzer=lambda *_args: {"provider": "error", "analysis": "Screen vision failed: no local model"},
            driver_factory=lambda: self.driver,
        )
        result = controller.observe()
        self.assertIn("No action observation was issued", result)
        self.assertNotIn("Observation ID:", result)

    def test_recovery_is_observe_only(self):
        result = self.controller.recover()
        self.assertIn("Observation ID:", result)
        self.driver.click.assert_not_called()
        self.driver.write.assert_not_called()
        self.driver.hotkey.assert_not_called()


if __name__ == "__main__":
    unittest.main()

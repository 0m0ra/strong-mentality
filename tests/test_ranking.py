import unittest

from database.crud import calculate_behavioral_rating, calculate_combined_rating, calculate_primary_rating
from database.models import User


class RatingTests(unittest.TestCase):
    def test_primary_rating_grows_with_completed_profile_and_photos(self):
        user = User(
            id=1,
            age=25,
            gender="male",
            city="Moscow",
            bio="Long enough profile bio",
            photos=["photo1", "photo2"],
            preferred_gender="female",
            preferred_city="Moscow",
            min_age=20,
            max_age=30,
        )

        self.assertGreaterEqual(calculate_primary_rating(user), 80)

    def test_behavioral_rating_uses_likes_skips_matches_and_dialogs(self):
        user = User(
            id=2,
            likes_received=8,
            skips_received=2,
            matches=3,
            dialogs_started=2,
        )

        self.assertGreater(calculate_behavioral_rating(user), 50)

    def test_combined_rating_sets_rating_parts(self):
        user = User(
            id=3,
            age=24,
            gender="female",
            city="Moscow",
            bio="Long enough profile bio",
            likes_received=3,
            skips_received=1,
            matches=1,
            referrals_count=2,
        )

        rating = calculate_combined_rating(user)

        self.assertGreater(rating, 0)
        self.assertGreater(user.primary_rating, 0)
        self.assertGreater(user.behavioral_rating, 0)


if __name__ == "__main__":
    unittest.main()

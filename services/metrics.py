from prometheus_client import Counter, Gauge

bot_starts_total = Counter("dating_bot_starts_total", "Total /start commands")
profiles_viewed_total = Counter("dating_bot_profiles_viewed_total", "Total shown profiles")
likes_total = Counter("dating_bot_likes_total", "Total likes")
skips_total = Counter("dating_bot_skips_total", "Total skips")
matches_total = Counter("dating_bot_matches_total", "Total matches")
registered_users_total = Counter("dating_bot_registered_users_total", "Total saved profiles")
last_rating_recalculation_users = Gauge("dating_bot_last_rating_recalculation_users", "Users processed by last rating recalculation")

# Database Schema

The schema defines **53 SQLAlchemy models** with UUID primary keys, timezone-aware UTC timestamps, `Numeric` columns for nutrition/health/financial values, and portable `JSON`/`JSONB` metadata columns.

- Initial Alembic revision: `50915387037d` (`alembic/versions/50915387037d_initial_schema_53_tables.py`).
- Groups:
  - Auth & Users (8): `users`, `user_profiles`, `user_roles`, `refresh_tokens`, `email_verification_tokens`, `password_reset_tokens`, `user_consents`, `audit_logs`
  - Health (6): `health_conditions`, `medications`, `allergies`, `health_goals`, `health_records`, `weight_logs`
  - Food & Nutrition (8): `food_sources`, `nutrient_definitions`, `foods`, `food_nutrients`, `food_aliases`, `recipes`, `recipe_ingredients`, `recipe_instructions`
  - Meals & Scanning (7): `meal_images`, `meals`, `meal_items`, `nutrition_snapshots`, `ai_jobs`, `meal_analyses`, `meal_feedback`
  - Diet Planning (6): `diet_plans`, `diet_plan_items`, `diet_plan_versions`, `diet_plan_feedback`, `shopping_lists`, `shopping_list_items`
  - AI Assistant (5): `ai_conversations`, `ai_messages`, `ai_usage_logs`, `ai_provider_logs`, `ai_prompt_versions`
  - Subscriptions (5): `subscription_products`, `subscriptions`, `purchase_events`, `subscription_events`, `entitlement_history`
  - System & Admin (8): `nutrition_rules`, `rule_reviews`, `educational_content`, `user_feedback`, `notification_records`, `feature_flags`, `scheduled_jobs`, `account_deletion_requests`

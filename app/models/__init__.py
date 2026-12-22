from app.models.ai import (
    AIConversation,
    AIMessage,
    AIPromptVersion,
    AIProviderLog,
    AIUsageLog,
)
from app.models.auth import (
    AuditLog,
    EmailVerificationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserConsent,
    UserProfile,
    UserRole,
)
from app.models.diet import (
    DietPlan,
    DietPlanFeedback,
    DietPlanItem,
    DietPlanVersion,
    ShoppingList,
    ShoppingListItem,
)
from app.models.food import (
    Food,
    FoodAlias,
    FoodNutrient,
    FoodSource,
    NutrientDefinition,
    Recipe,
    RecipeIngredient,
    RecipeInstruction,
)
from app.models.health import (
    Allergy,
    HealthCondition,
    HealthGoal,
    HealthRecord,
    Medication,
    WeightLog,
)
from app.models.meal import (
    AIJob,
    Meal,
    MealAnalysis,
    MealFeedback,
    MealImage,
    MealItem,
    NutritionSnapshot,
)
from app.models.subscription import (
    EntitlementHistory,
    PurchaseEvent,
    Subscription,
    SubscriptionEvent,
    SubscriptionProduct,
)
from app.models.system import (
    AccountDeletionRequest,
    EducationalContent,
    FeatureFlag,
    NotificationRecord,
    NutritionRule,
    RateLimitEntry,
    RuleReview,
    ScheduledJob,
    UserFeedback,
)

__all__ = [
    # Auth (8)
    "User",
    "UserProfile",
    "UserRole",
    "RefreshToken",
    "EmailVerificationToken",
    "PasswordResetToken",
    "UserConsent",
    "AuditLog",
    # Health (6)
    "HealthCondition",
    "Medication",
    "Allergy",
    "HealthGoal",
    "HealthRecord",
    "WeightLog",
    # Food (8)
    "FoodSource",
    "NutrientDefinition",
    "Food",
    "FoodNutrient",
    "FoodAlias",
    "Recipe",
    "RecipeIngredient",
    "RecipeInstruction",
    # Meal (7)
    "MealImage",
    "Meal",
    "MealItem",
    "NutritionSnapshot",
    "AIJob",
    "MealAnalysis",
    "MealFeedback",
    # Diet (6)
    "DietPlan",
    "DietPlanItem",
    "DietPlanVersion",
    "DietPlanFeedback",
    "ShoppingList",
    "ShoppingListItem",
    # AI (5)
    "AIConversation",
    "AIMessage",
    "AIUsageLog",
    "AIProviderLog",
    "AIPromptVersion",
    # Subscriptions (5)
    "SubscriptionProduct",
    "Subscription",
    "PurchaseEvent",
    "SubscriptionEvent",
    "EntitlementHistory",
    # System (8)
    "NutritionRule",
    "RuleReview",
    "EducationalContent",
    "UserFeedback",
    "NotificationRecord",
    "FeatureFlag",
    "ScheduledJob",
    "AccountDeletionRequest",
    "RateLimitEntry",
]

from random import Random
from types import SimpleNamespace

from app.schemas.meals import LocalMealPreview, LocalMealSuggestions
from app.services import meal_e5


class InvalidPantry(ValueError):
    pass


class LocalMealService:
    def __init__(self) -> None:
        model_dir = meal_e5.ARTIFACTS / 'model'
        full = meal_e5.FULL_ARTIFACTS
        self.recipes, digest = meal_e5.catalog(full / 'local-recipes.jsonl')
        self.vectors = meal_e5.checked_vectors(
            SimpleNamespace(model_dir=model_dir, index=full / 'all-recipes.npz'),
            self.recipes,
            digest,
        )
        self.aliases = meal_e5.ingredient_aliases(self.recipes)
        self.encoder = meal_e5.load_encoder(model_dir)

    def suggest(self, preferences: LocalMealPreview) -> LocalMealSuggestions:
        try:
            pantry = meal_e5.pantry_items(preferences.pantry, self.aliases)
        except ValueError as error:
            raise InvalidPantry(str(error)) from error
        vector = meal_e5.encode_texts(*self.encoder, [meal_e5.query_text(preferences, pantry)])[0]
        result = meal_e5.present_suggestions(self.recipes, self.vectors @ vector, preferences, pantry, rng=Random())
        return LocalMealSuggestions.model_validate(result)

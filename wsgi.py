import os

from app import create_app


config_object = "app.config.ProductionConfig" if os.environ.get("APP_ENV", "production") == "production" else None
app = create_app(config_object)

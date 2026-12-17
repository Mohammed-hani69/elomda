import os

from app import create_app

config_object = "app.config.ProductionConfig" if os.environ.get("APP_ENV", "development") == "production" else None
app = create_app(config_object)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=app.config["DEBUG"])

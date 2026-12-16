import logging

from config import Config
from database import Database
from gamma_api import GammaAPI
from handlers import PresentationBot
from telegram_api import TelegramAPI


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    config = Config.load()
    app = PresentationBot(
        config=config,
        database=Database(config.database_path),
        telegram=TelegramAPI(config.bot_token),
        gamma=GammaAPI(
            config.gamma_api_key,
            quality=config.gamma_quality,
            engine=config.gamma_engine,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()

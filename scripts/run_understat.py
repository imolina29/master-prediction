import logging
import sys
from datetime import date

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def main(argv: list[str] | None = None, today: date | None = None):
    from backend.etl import understat
    from backend.seasons import season_start_year

    argv = sys.argv[1:] if argv is None else argv
    if "--current" in argv:
        # Current and previous season: covers the summer changeover.
        # Understat keys a season by its start year, like season_start_year.
        season = season_start_year(today or date.today())
        result = understat.scrape_all(start_season=season - 1, end_season=season)
    else:
        result = understat.scrape_all()

    logging.info("Understat scrape result: %s", result)
    if result["loaded"] == 0 or result["failed"]:
        logging.error(
            "Understat incompleto: %d filas cargadas, fallos en %s. "
            "Las features xG quedarán desactualizadas.",
            result["loaded"],
            result["failed"],
        )
        sys.exit(1)


if __name__ == "__main__":
    main()

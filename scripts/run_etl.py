import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def main():
    from backend.etl import pipeline

    result = pipeline.run_pipeline()
    logging.info("Pipeline result: %s", result)
    if result["loaded"] == 0 or result["failed"]:
        logging.error(
            "ETL football-data.co.uk incompleto: %d filas cargadas, fallos en %s.",
            result["loaded"],
            result["failed"],
        )
        sys.exit(1)


if __name__ == "__main__":
    main()

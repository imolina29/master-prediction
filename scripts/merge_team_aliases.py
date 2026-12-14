"""Fold rows stored under alias team names into canonical rows.

Dry run by default; pass --apply to write. Safe to rerun: a second run plans nothing.
"""

import argparse
import logging

from backend.db.client import get_supabase
from backend.db.helpers import fetch_all
from backend.etl.alias_merge import AliasMergePlan, plan_alias_merge
from backend.services.teams import TeamNormalizer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
TABLES = ("matches", "predictions")


def apply_plan(client, table: str, plan: AliasMergePlan) -> None:
    for row_id, values in plan.fills + plan.renames:
        client.table(table).update(values).eq("id", row_id).execute()
    for row_id in plan.deletes:
        client.table(table).delete().eq("id", row_id).execute()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    client = get_supabase()
    normalize = TeamNormalizer().normalize
    for table in TABLES:
        plan = plan_alias_merge(fetch_all(client, table), normalize)
        logging.info(
            "%s: %d renames, %d fills, %d deletes",
            table,
            len(plan.renames),
            len(plan.fills),
            len(plan.deletes),
        )
        if args.apply and not plan.is_empty():
            apply_plan(client, table, plan)
            logging.info("%s: applied", table)


if __name__ == "__main__":
    main()

import logging

from sqlalchemy import TextClause, bindparam, text

from ..config import Settings

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


def construct_eligibility_query(
    sql_queries_and_set_operators: list[tuple],
) -> TextClause:
    """Combine ordered eligibility SQL rules with their configured set operators."""
    try:
        if not sql_queries_and_set_operators or not isinstance(
            sql_queries_and_set_operators, list
        ):
            return None

        query_parts = []
        for idx, (sql, set_op) in enumerate(sql_queries_and_set_operators):
            if not sql:
                continue
            if idx == 0:
                query_parts.append(sql)
            else:
                op = set_op if (set_op and set_op != "NONE") else "UNION"
                if op not in ("UNION", "INTERSECT", "EXCEPT", "UNION ALL"):
                    raise ValueError(f"Unsupported eligibility set operator: {op}")
                query_parts.append(f"{op} {sql}")

        final_query = " ".join(query_parts).strip().rstrip(";")
        if not final_query:
            return None
        _logger.debug("Constructed eligibility query: %s", final_query)
        return text(final_query)
    except Exception:
        _logger.exception("Unable to construct eligibility query")
        return None


def filter_eligibility_query(query: TextClause, registrant_ids: list) -> TextClause:
    """Restrict an eligibility query to registrants in the approved enrolment list."""
    if query is None:
        raise ValueError("Cannot filter an empty eligibility query")
    ids = list(dict.fromkeys(str(value) for value in (registrant_ids or []) if value))
    if not ids:
        raise ValueError("Approved enrolment list contains no registrant IDs")
    sql = (
        "SELECT * FROM ("
        + query.text.strip().rstrip(";")
        + ") AS approved_eligible "
        + "WHERE internal_record_id IN :registrant_ids"
    )
    return text(sql).bindparams(
        bindparam("registrant_ids", value=ids, expanding=True)
    )


def construct_priority_query(sql_queries: list, registrant_ids: list) -> TextClause:
    """Intersect priority rules and bind the approved enrolment IDs safely."""
    if not sql_queries or not isinstance(sql_queries, list):
        raise ValueError("No valid priority-rule SQL queries were configured")
    ids = list(dict.fromkeys(str(value) for value in (registrant_ids or []) if value))
    if not ids:
        raise ValueError("Approved enrolment list contains no registrant IDs")
    clean_queries = [str(query).strip().rstrip(";") for query in sql_queries if query]
    if not clean_queries:
        raise ValueError("Priority-rule SQL queries are empty")
    intersect_query = " INTERSECT ".join(clean_queries)
    sql = (
        "SELECT * FROM ("
        + intersect_query
        + ") AS priority_eligible "
        + "WHERE internal_record_id IN :registrant_ids"
    )
    return text(sql).bindparams(
        bindparam("registrant_ids", value=ids, expanding=True)
    )

def page(records, cursor, limit):
    ordered = sorted(records, key=lambda row: (row["created"], row["id"]))
    if cursor is not None:
        ordered = [row for row in ordered if (row["created"], row["id"]) > tuple(cursor)]
    items = ordered[:limit]
    next_cursor = [items[-1]["created"], items[-1]["id"]] if len(ordered) > limit else None
    return {"items": items, "next_cursor": next_cursor}

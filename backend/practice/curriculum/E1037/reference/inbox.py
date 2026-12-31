def accepted(events):
    seen = set()
    result = []
    for event in events:
        key = (event["tenant"], event["id"])
        if key not in seen:
            seen.add(key)
            result.append(event.copy())
    return result

"""Credential presence and optional live catalogue checks, without printing secrets."""


def inspect(providers, live=False):
    rows = []
    for name, provider in providers.items():
        row = {"provider": name, "configured": False, "catalogue": "not checked",
               "inference": "not checked"}
        if getattr(provider, "compatible_endpoint", False) is True:
            row.update({
                "kind": "compatible_endpoint",
                "name": getattr(provider, "endpoint_name", ""),
                "base_url": getattr(provider, "base_url", ""),
                "free": getattr(provider, "free_lane", False) is True,
                "enabled": getattr(provider, "enabled", True) is not False,
            })
        try:
            row["configured"] = bool(provider.validate_api_key())
            if row["configured"] and live:
                models = provider.list_models()
                row["models"] = len(models)
                row["catalogue"] = "listed (provider may use an offline fallback)" if models else "empty"
                if getattr(provider, "compatible_endpoint", False) is True:
                    free = provider.free_models()
                    row.update({
                        "endpoint_exists": getattr(provider, "discovery_error", None) is None,
                        "free_models": len(free),
                        "free_model_ids": free,
                    })
                    if getattr(provider, "discovery_error", None):
                        row["catalogue"] = "unavailable"
        except Exception as error:
            # Provider/network exception strings can include request URLs or headers.
            row["catalogue"] = "failed"
            row["error"] = type(error).__name__
        rows.append(row)
    return rows

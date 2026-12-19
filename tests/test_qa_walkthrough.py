"""The offline walkthrough embeds only allowlisted, reproducible statistics."""
def walkthrough_data():
    import json
    from scripts.qa_scorecard import DIRECTORY, scorecard

    def read(name):
        return json.loads((DIRECTORY / f"{name}.json").read_bytes())

    def bits(r):
        if not r:
            return None
        return [int(r[key]) for key in ("support", "complete", "citation", "gap", "strict")]

    rows = []
    for window, result in zip(read("windows")["rows"], read("verdicts")["rows"], strict=True):
        assert window["index"] == result["index"]
        rows.append([window["index"], int(window["retrieved"]), int(window.get("selected", False)),
                     window.get("flagged_lines", 0), bits(result["original"]), bits(result["guarded"])])
    return dict(rows=rows, totals=scorecard(), flips=read("stability")["flips"],
                times=[{arm: obj["summary"] for arm, obj in read(name).items()}
                       for name in ("loopback", "loopback-1", "loopback-2")])


def test_walkthrough_embeds_only_recomputed_fields():
    import json
    from scripts.qa_scorecard import DIRECTORY

    page = (DIRECTORY / "walkthrough.html").read_text("utf8")
    data = page.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(data) == walkthrough_data()

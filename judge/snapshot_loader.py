"""Load only the source files in a trusted dependency closure."""


def scope(nodes, key):
    by_key = {n["key"]: n for n in nodes}
    ordered, active, done = [], set(), set()

    def visit(k):
        if k in done:
            return
        if k in active or k not in by_key:
            raise ValueError("依赖无效")
        active.add(k)
        for dep in by_key[k]["prerequisiteKeys"]:
            visit(dep)
        active.remove(k)
        done.add(k)
        ordered.append(k)

    visit(key)
    return ordered


def scoped_files(nodes, key, files):
    keys = set(scope(nodes, key))
    paths = [n["file"] for n in nodes if n["key"] in keys]
    if any(not p or "/" in p or "\\" in p or not p.endswith(".py") for p in paths):
        raise ValueError("文件路径无效")
    return {p: files[p] for p in paths}


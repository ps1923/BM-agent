"""Read the declared business parameter without importing or executing student code."""
import ast


class ParameterError(ValueError):
    pass


def _assignment(source: str) -> tuple[ast.Module, ast.Constant]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        raise ParameterError("passed.py 语法错误") from exc
    declarations = []
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "PASS_SCORE" for t in statement.targets):
                if len(statement.targets) != 1:
                    raise ParameterError("PASS_SCORE 仅支持独立整数赋值")
                declarations.append(statement.value)
        elif isinstance(statement, (ast.AnnAssign, ast.AugAssign)) and isinstance(statement.target, ast.Name):
            if statement.target.id == "PASS_SCORE":
                raise ParameterError("PASS_SCORE 仅支持独立整数赋值")
    class ModuleWrites(ast.NodeVisitor):
        def __init__(self):
            self.count = 0

        def visit_Name(self, node):
            if node.id == "PASS_SCORE" and isinstance(node.ctx, (ast.Store, ast.Del)):
                self.count += 1

        def visit_FunctionDef(self, node):
            pass

        visit_AsyncFunctionDef = visit_FunctionDef
        visit_ClassDef = visit_FunctionDef
        visit_Lambda = visit_FunctionDef

    writes = ModuleWrites()
    writes.visit(tree)
    if writes.count != 1:
        raise ParameterError("PASS_SCORE 必须是唯一的顶层整数常量")
    if len(declarations) != 1 or not isinstance(declarations[0], ast.Constant):
        raise ParameterError("PASS_SCORE 必须是唯一的顶层整数常量")
    value = declarations[0].value
    if type(value) is not int or not 0 <= value <= 100:
        raise ParameterError("PASS_SCORE 必须为 0 至 100 的整数")
    return tree, declarations[0]


def read_threshold(source: str) -> int:
    return _assignment(source)[1].value


def with_threshold(source: str, value: int) -> str:
    if type(value) is not int or not 0 <= value <= 100:
        raise ParameterError("阈值无效")
    tree, constant = _assignment(source)
    constant.value = value
    return ast.unparse(tree) + "\n"


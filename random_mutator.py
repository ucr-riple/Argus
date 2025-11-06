"""
Python Random Code Mutation Engine

This module provides a lightweight Python code mutation system that generates mutants by applying small changes to source code. It is intended for validating test effectiveness and studying program robustness.

Key features:
- Abstract mutation operator interface
- Multiple mutation operations (operator replacement, variable renaming, statement deletion, etc.)
- Random traversal engine
- Reproducible random seed control
- CLI and API support

Author: Zi Yang
Version: 1.0.0
"""

import ast
import random
import copy
import sys
import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple, Type, Set
from enum import Enum
from contextlib import redirect_stderr, redirect_stdout


# Default Python runtime implicit globals (whitelist; avoid false positives in semantic validation)
DEFAULT_PY_GLOBALS = {"__name__", "__file__", "__package__", "__doc__", "__builtins__", "__spec__"}

class MutationContext:
    """Mutation context used to carry state during a mutation session."""
    
    def __init__(self, seed: Optional[int] = None):
        self.random = random.Random(seed)
        self.applied_mutations = []
        self.mutation_count = 0
        self.seed = seed
        self.coverage_info = {}  # Coverage information
        self.semantic_info = {}  # Semantic information
        # Dependency-guided priority strategy (user-defined dependency identifiers injected via CLI/API)
        self.priority_dependencies: Set[str] = set()
    
    def record_mutation(self, operator_name: str, node_info: str, line_number: Optional[int] = None):
        """Record an applied mutation.
        
        Args:
            operator_name: Mutation operator name
            node_info: Description of the target node
            line_number: Line number where the mutation occurred
        """
        mutation_record = {
            'operator': operator_name,
            'node': node_info,
            'step': self.mutation_count
        }
        
        if line_number is not None:
            mutation_record['line'] = line_number
            
        self.applied_mutations.append(mutation_record)
        self.mutation_count += 1


class MutationOperator(ABC):
    """Abstract base class for mutation operators.
    
    All mutation operators should inherit from this class and implement apply().
    """
    
    def __init__(self, name: str, weight: float = 1.0):
        self.name = name
        self.weight = weight
    
    @abstractmethod
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Apply the mutation operation.
        
        Args:
            tree: AST tree
            ctx: Mutation context
            
        Returns:
            bool: Whether the mutation was successfully applied
        """
        pass
    
    @abstractmethod
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether this mutation operator can be applied.
        
        Args:
            tree: AST tree
            
        Returns:
            bool: Whether it can be applied
        """
        pass

    # ===== Unified dependency matching helpers =====
    @staticmethod
    def _normalize_dep(s: Optional[str]) -> str:
        try:
            return str(s).strip().lower() if isinstance(s, str) else ""
        except Exception:
            return ""

    @staticmethod
    def match_dependencies(node: ast.AST, dependencies: Set[str]) -> bool:
        """Determine whether the given AST node matches the dependency set.
        Covered identifier types:
          - Name.id, FunctionDef.name, ClassDef.name, arg.arg, keyword.arg
          - Attribute.attr
          - alias.name (import alias, if present)
        """
        if not dependencies:
            return False
        deps = {MutationOperator._normalize_dep(d) for d in dependencies}
        try:
            # Direct matches
            if isinstance(node, ast.Name) and MutationOperator._normalize_dep(node.id) in deps:
                return True
            if isinstance(node, ast.Attribute) and MutationOperator._normalize_dep(node.attr) in deps:
                return True
            if isinstance(node, ast.FunctionDef) and MutationOperator._normalize_dep(getattr(node, 'name', '')) in deps:
                return True
            if isinstance(node, ast.ClassDef) and MutationOperator._normalize_dep(getattr(node, 'name', '')) in deps:
                return True
            if isinstance(node, ast.arg) and MutationOperator._normalize_dep(getattr(node, 'arg', '')) in deps:
                return True
            if isinstance(node, ast.keyword) and MutationOperator._normalize_dep(getattr(node, 'arg', '')) in deps:
                return True
            if isinstance(node, ast.alias):
                name = MutationOperator._normalize_dep(getattr(node, 'name', ''))
                if name in deps:
                    return True
                # alias.name may contain dots; match by splitting into parts
                parts = [p.strip() for p in name.split('.') if p.strip()]
                if any(p in deps for p in parts):
                    return True
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and MutationOperator._normalize_dep(func.id) in deps:
                    return True
                if isinstance(func, ast.Attribute) and MutationOperator._normalize_dep(func.attr) in deps:
                    return True
                # Match keyword argument names
                for kw in getattr(node, 'keywords', []) or []:
                    if isinstance(kw, ast.keyword) and MutationOperator._normalize_dep(getattr(kw, 'arg', '')) in deps:
                        return True
            # Walk subtree to improve coverage
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and MutationOperator._normalize_dep(n.id) in deps:
                    return True
                if isinstance(n, ast.Attribute) and MutationOperator._normalize_dep(n.attr) in deps:
                    return True
                if isinstance(n, ast.arg) and MutationOperator._normalize_dep(getattr(n, 'arg', '')) in deps:
                    return True
                if isinstance(n, ast.keyword) and MutationOperator._normalize_dep(getattr(n, 'arg', '')) in deps:
                    return True
            return False
        except Exception:
            return False


class ArithmeticOperatorMutator(MutationOperator):
    """Mutation operator that replaces arithmetic operators."""
    
    # Arithmetic operator mapping table
    OPERATOR_MAP = {
        ast.Add: [ast.Sub, ast.Mult, ast.Div],
        ast.Sub: [ast.Add, ast.Mult, ast.Div],
        ast.Mult: [ast.Add, ast.Sub, ast.Div],
        ast.Div: [ast.Add, ast.Sub, ast.Mult],
        ast.Mod: [ast.Add, ast.Sub, ast.Mult],
        ast.Pow: [ast.Mult, ast.Div],
        ast.FloorDiv: [ast.Div, ast.Mult]
    }
    
    def __init__(self):
        super().__init__("ArithmeticOperatorMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether arithmetic operators exist that can be mutated."""
        self.target_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp) and type(node.op) in self.OPERATOR_MAP:
                self.target_nodes.append(node)
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Replace an arithmetic operator."""
        if not self.can_apply(tree):
            return False
        
        # Randomly pick a target node
        target_node = ctx.random.choice(self.target_nodes)
        old_op = type(target_node.op)
        
        # Randomly select a replacement operator
        new_op_class = ctx.random.choice(self.OPERATOR_MAP[old_op])
        target_node.op = new_op_class()
        
        # Record mutation
        ctx.record_mutation(
            self.name,
            f"Line {getattr(target_node, 'lineno', 'unknown')}: Replace arithmetic operator {old_op.__name__} -> {new_op_class.__name__}",
            getattr(target_node, 'lineno', None)
        )
        
        return True


class VariableRenameMutator(MutationOperator):
    """Variable renaming mutator (function-scope consistency).
    
    Goal: consistently rename a selected local variable within a single function scope, including:
    - Function parameters (posonlyargs/args/kwonlyargs/vararg/kwarg)
    - All ast.Name references (Load/Store/Del) within that function body
    - Store targets produced by for/with/assignments
    
    Constraints:
    - Do not enter nested function/class/lambda scopes
    - Do not rename attribute names (obj.attr)
    - Exclude symbols declared with global/nonlocal
    - Do not rename across different functions
    """
    
    def __init__(self):
        super().__init__("VariableRenameMutator")
        # Candidates: [(func_node, var_name)]
        self.candidates: List[Tuple[ast.AST, str]] = []
    
    # ============== Internal utilities ==============
    @staticmethod
    def _iter_func_nodes(tree: ast.AST) -> List[ast.AST]:
        return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    
    @staticmethod
    def _skip_nested(node: ast.AST) -> bool:
        return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda))
    
    @staticmethod
    def _collect_global_nonlocal(func: ast.AST) -> Tuple[Set[str], Set[str]]:
        g, nl = set(), set()
        for n in ast.walk(func):
            if isinstance(n, ast.Global):
                g.update(n.names)
            elif isinstance(n, ast.Nonlocal):
                nl.update(n.names)
        return g, nl
    
    @staticmethod
    def _iter_nodes_in_function(func: ast.AST):
        # Traverse only the function body; skip nested functions/classes/lambdas
        stack = list(getattr(func, 'body', []))
        while stack:
            n = stack.pop()
            yield n
            if not VariableRenameMutator._skip_nested(n):
                for child in ast.iter_child_nodes(n):
                    stack.append(child)
    
    @staticmethod
    def _collect_locals_in_function(func: ast.AST) -> Set[str]:
        """Collect only local variable identifiers (Store/Del) inside the function body; exclude parameters."""
        locals_: Set[str] = set()
        for n in VariableRenameMutator._iter_nodes_in_function(func):
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                locals_.add(n.id)
        return locals_
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are local variables inside functions that can be renamed."""
        self.candidates = []
        func_nodes = self._iter_func_nodes(tree)
        for fn in func_nodes:
            globals_, nonlocals_ = self._collect_global_nonlocal(fn)
            locals_ = self._collect_locals_in_function(fn)
            # Filter out builtins and global/nonlocal
            for name in locals_:
                if name.startswith('__'):
                    continue
                if name in ['print', 'len', 'range', 'str', 'int', 'float', 'dict', 'list', 'set', 'tuple']:
                    continue
                if name in globals_ or name in nonlocals_:
                    continue
                self.candidates.append((fn, name))
        return len(self.candidates) > 0
    
    class FunctionScopeRenamer(ast.NodeTransformer):
        """Transformer that performs consistent renaming within a specific function scope."""
        def __init__(self, target_func: ast.AST, old: str, new: str, globals_: Set[str], nonlocals_: Set[str]):
            self.target_func = target_func
            self.old = old
            self.new = new
            self.globals_ = set(globals_)
            self.nonlocals_ = set(nonlocals_)
            self.first_renamed_lineno: Optional[int] = None
        
        # Skip nested scopes
        def visit_ClassDef(self, node: ast.ClassDef):
            return node
        def visit_Lambda(self, node: ast.Lambda):
            return node
        def visit_FunctionDef(self, node: ast.FunctionDef):
            if node is not self.target_func:
                return node
            # Rename parameters
            self._rename_args(node.args)
            # Continue visiting the function body (visit_* already skips nested items)
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
            if node is not self.target_func:
                return node
            self._rename_args(node.args)
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        
        def _rename_args(self, args: ast.arguments):
            def rename_arg(a: ast.arg):
                if a and a.arg == self.old and self.old not in self.globals_ and self.old not in self.nonlocals_:
                    a.arg = self.new
            for a in getattr(args, 'posonlyargs', []):
                rename_arg(a)
            for a in getattr(args, 'args', []):
                rename_arg(a)
            for a in getattr(args, 'kwonlyargs', []):
                rename_arg(a)
            if getattr(args, 'vararg', None):
                rename_arg(args.vararg)
            if getattr(args, 'kwarg', None):
                rename_arg(args.kwarg)
        
        def visit_Global(self, node: ast.Global):
            # Track so we skip these names
            self.globals_.update(node.names)
            return node
        
        def visit_Nonlocal(self, node: ast.Nonlocal):
            self.nonlocals_.update(node.names)
            return node
        
        def visit_Name(self, node: ast.Name):
            if node.id == self.old and self.old not in self.globals_ and self.old not in self.nonlocals_:
                node.id = self.new
                if self.first_renamed_lineno is None and hasattr(node, 'lineno'):
                    self.first_renamed_lineno = node.lineno
            return node
    
    class CallKeywordSync(ast.NodeTransformer):
        """Synchronize keyword arguments in calls within the same file.
        When a target function parameter is renamed from old -> new, all keyword calls to that function in the same module will update keyword.arg from old to new.
        - Only handles keyword arguments; positional arguments are unchanged.
        - Matches direct function calls (ast.Name) and safe attribute calls (ast.Attribute.attr equals the function name).
        - Does not cross files; does not attempt to resolve complex aliases or module bindings.
        """
        def __init__(self, func_name: str, old_kw: str, new_kw: str):
            self.func_name = func_name
            self.old_kw = old_kw
            self.new_kw = new_kw
            self.updated_lines: List[int] = []
        
        def visit_Call(self, node: ast.Call):
            try:
                is_target = False
                if isinstance(node.func, ast.Name) and node.func.id == self.func_name:
                    is_target = True
                elif isinstance(node.func, ast.Attribute) and getattr(node.func, 'attr', None) == self.func_name:
                    # Attribute call may refer to a symbol within the same file or a method on another object; for safety, allow but only rename the keyword name without altering semantics
                    is_target = True
                
                if is_target and getattr(node, 'keywords', None):
                    for kw in node.keywords:
                        # Note: kw.arg is None for **kwargs; skip those
                        if kw.arg == self.old_kw:
                            kw.arg = self.new_kw
                            if hasattr(node, 'lineno') and isinstance(node.lineno, int):
                                self.updated_lines.append(node.lineno)
                
                # Continue visiting
                self.generic_visit(node)
                return node
            except Exception:
                return node
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Perform pure variable identifier renaming within a single function scope (excluding parameter renaming and call keyword sync)."""
        if not self.can_apply(tree):
            return False

        # Coverage priority: if coverage info exists, prefer candidates whose function bodies contain executed lines
        coverage_lines: Set[int] = set()
        try:
            if hasattr(ctx, 'coverage_info') and ctx.coverage_info:
                coverage_lines = set(ctx.coverage_info)
        except Exception:
            coverage_lines = set()

        # Dependency priority: when ctx.priority_dependencies is non-empty, prefer candidates where variable name or function name matches dependencies
        deps: Set[str] = set()
        try:
            if hasattr(ctx, 'priority_dependencies') and ctx.priority_dependencies:
                deps = {str(d).lower() for d in ctx.priority_dependencies}
        except Exception:
            deps = set()

        def func_has_covered_line(fn: ast.AST) -> bool:
            for n in ast.walk(fn):
                ln = getattr(n, 'lineno', None)
                if isinstance(ln, int) and ln in coverage_lines:
                    return True
            return False

        candidates = list(self.candidates)

        preferred_candidates: List[Tuple[ast.AST, str]] = []
        name_matched: List[Tuple[ast.AST, str]] = []
        func_matched: List[Tuple[ast.AST, str]] = []
        if deps:
            for fn, name in candidates:
                fn_name = getattr(fn, 'name', '')
                if isinstance(name, str) and name.lower() in deps:
                    name_matched.append((fn, name))
                elif isinstance(fn_name, str) and fn_name.lower() in deps:
                    func_matched.append((fn, name))
            preferred_candidates = name_matched if name_matched else func_matched

        def choose_from(cands: List[Tuple[ast.AST, str]]) -> Tuple[ast.AST, str]:
            if coverage_lines:
                covered_cands = [(fn, name) for (fn, name) in cands if func_has_covered_line(fn)]
            else:
                covered_cands = []
            if covered_cands:
                return ctx.random.choice(covered_cands)
            return ctx.random.choice(cands)

        target_func, old_name = choose_from(preferred_candidates or candidates)
        new_name = f"mutated_{old_name}_{ctx.random.randint(1000, 9999)}"

        # Rename the variable identifier only within the function scope (do not modify parameters)
        globals_, nonlocals_ = self._collect_global_nonlocal(target_func)

        class FunctionVarRenamer(ast.NodeTransformer):
            def __init__(self, target_func: ast.AST, old: str, new: str, globals_: Set[str], nonlocals_: Set[str]):
                self.target_func = target_func
                self.old = old
                self.new = new
                self.globals_ = set(globals_)
                self.nonlocals_ = set(nonlocals_)
                self.first_renamed_lineno: Optional[int] = None
            def visit_FunctionDef(self, node: ast.FunctionDef):
                if node is not self.target_func:
                    return node
                node.body = [self.visit(stmt) for stmt in node.body]
                return node
            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
                if node is not self.target_func:
                    return node
                node.body = [self.visit(stmt) for stmt in node.body]
                return node
            def visit_Global(self, node: ast.Global):
                self.globals_.update(node.names)
                return node
            def visit_Nonlocal(self, node: ast.Nonlocal):
                self.nonlocals_.update(node.names)
                return node
            def visit_Name(self, node: ast.Name):
                if node.id == self.old and self.old not in self.globals_ and self.old not in self.nonlocals_:
                    node.id = self.new
                    if self.first_renamed_lineno is None and hasattr(node, 'lineno'):
                        self.first_renamed_lineno = node.lineno
                return node

        renamer = FunctionVarRenamer(target_func, old_name, new_name, globals_, nonlocals_)
        renamer.visit(target_func)

        # Record mutation (without call keyword sync info)
        first_line = renamer.first_renamed_lineno or getattr(target_func, 'lineno', None)
        ctx.record_mutation(
            self.name,
            f"Line {first_line or 'unknown'}: Renamed local variable within function scope {old_name} -> {new_name}",
            first_line
        )
        return True


class ParamRenameMutator(MutationOperator):
    """Function parameter renaming mutator (including same-file call keyword synchronization).
    When dependencies match a function parameter (e.g., vip) or the function name (e.g., score_user), prefer renaming that parameter and synchronizing keyword names in calls within the same file.
    Positional argument calls are not changed; scope limited to the same source file.
    """
    def __init__(self):
        super().__init__("ParamRenameMutator")
        self.candidates: List[Tuple[ast.AST, str]] = []
    @staticmethod
    def _iter_func_nodes(tree: ast.AST) -> List[ast.AST]:
        return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    @staticmethod
    def _collect_params(fn: ast.AST) -> List[str]:
        names: List[str] = []
        args = getattr(fn, 'args', None)
        if isinstance(args, ast.arguments):
            for a in getattr(args, 'posonlyargs', []):
                names.append(a.arg)
            for a in getattr(args, 'args', []):
                names.append(a.arg)
            for a in getattr(args, 'kwonlyargs', []):
                names.append(a.arg)
            if getattr(args, 'vararg', None):
                names.append(args.vararg.arg)
            if getattr(args, 'kwarg', None):
                names.append(args.kwarg.arg)
        return names
    def can_apply(self, tree: ast.AST) -> bool:
        self.candidates = []
        for fn in ParamRenameMutator._iter_func_nodes(tree):
            for name in ParamRenameMutator._collect_params(fn):
                if not name or name.startswith('__'):
                    continue
                if name in ['print', 'len', 'range', 'str', 'int', 'float', 'dict', 'list', 'set', 'tuple']:
                    continue
                self.candidates.append((fn, name))
        return len(self.candidates) > 0
    class ParamScopeRenamer(ast.NodeTransformer):
        def __init__(self, target_func: ast.AST, old: str, new: str, globals_: Set[str], nonlocals_: Set[str]):
            self.target_func = target_func
            self.old = old
            self.new = new
            self.globals_ = set(globals_)
            self.nonlocals_ = set(nonlocals_)
            self.first_renamed_lineno: Optional[int] = None
        def visit_ClassDef(self, node: ast.ClassDef):
            return node
        def visit_Lambda(self, node: ast.Lambda):
            return node
        def visit_FunctionDef(self, node: ast.FunctionDef):
            if node is not self.target_func:
                return node
            self._rename_args(node.args)
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
            if node is not self.target_func:
                return node
            self._rename_args(node.args)
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        def _rename_args(self, args: ast.arguments):
            def rename_arg(a: ast.arg):
                if a and a.arg == self.old and self.old not in self.globals_ and self.old not in self.nonlocals_:
                    a.arg = self.new
            for a in getattr(args, 'posonlyargs', []):
                rename_arg(a)
            for a in getattr(args, 'args', []):
                rename_arg(a)
            for a in getattr(args, 'kwonlyargs', []):
                rename_arg(a)
            if getattr(args, 'vararg', None):
                rename_arg(args.vararg)
            if getattr(args, 'kwarg', None):
                rename_arg(args.kwarg)
        def visit_Global(self, node: ast.Global):
            self.globals_.update(node.names)
            return node
        def visit_Nonlocal(self, node: ast.Nonlocal):
            self.nonlocals_.update(node.names)
            return node
        def visit_Name(self, node: ast.Name):
            if node.id == self.old and self.old not in self.globals_ and self.old not in self.nonlocals_:
                node.id = self.new
                if self.first_renamed_lineno is None and hasattr(node, 'lineno'):
                    self.first_renamed_lineno = node.lineno
            return node
    class CallKeywordSync(ast.NodeTransformer):
        def __init__(self, func_name: str, old_kw: str, new_kw: str):
            self.func_name = func_name
            self.old_kw = old_kw
            self.new_kw = new_kw
            self.updated_lines: List[int] = []
        def visit_Call(self, node: ast.Call):
            try:
                is_target = False
                if isinstance(node.func, ast.Name) and node.func.id == self.func_name:
                    is_target = True
                elif isinstance(node.func, ast.Attribute) and getattr(node.func, 'attr', None) == self.func_name:
                    is_target = True
                if is_target and getattr(node, 'keywords', None):
                    for kw in node.keywords:
                        if kw.arg == self.old_kw:
                            kw.arg = self.new_kw
                            if hasattr(node, 'lineno') and isinstance(node.lineno, int):
                                self.updated_lines.append(node.lineno)
                self.generic_visit(node)
                return node
            except Exception:
                return node
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        if not self.can_apply(tree):
            return False
        coverage_lines: Set[int] = set(getattr(ctx, 'coverage_info', set()) or set())
        deps: Set[str] = set(getattr(ctx, 'priority_dependencies', set()) or set())
        candidates = list(self.candidates)
        param_matched: List[Tuple[ast.AST, str]] = []
        func_matched: List[Tuple[ast.AST, str]] = []
        if deps:
            for fn, name in candidates:
                fn_name = getattr(fn, 'name', '')
                if isinstance(name, str) and MutationOperator._normalize_dep(name) in deps:
                    param_matched.append((fn, name))
                elif isinstance(fn_name, str) and MutationOperator._normalize_dep(fn_name) in deps:
                    func_matched.append((fn, name))
        preferred = param_matched if param_matched else func_matched
        def func_has_covered_line(fn: ast.AST) -> bool:
            for n in ast.walk(fn):
                ln = getattr(n, 'lineno', None)
                if isinstance(ln, int) and ln in coverage_lines:
                    return True
            return False
        def choose_from(cands: List[Tuple[ast.AST, str]]) -> Tuple[ast.AST, str]:
            if coverage_lines:
                covered_cands = [(fn, name) for (fn, name) in cands if func_has_covered_line(fn)]
                if covered_cands:
                    return ctx.random.choice(covered_cands)
            return ctx.random.choice(cands)
        target_func, old_name = choose_from(preferred or candidates)
        new_name = f"mutated_{old_name}_{ctx.random.randint(1000, 9999)}"
        globals_, nonlocals_ = VariableRenameMutator._collect_global_nonlocal(target_func)
        renamer = ParamRenameMutator.ParamScopeRenamer(target_func, old_name, new_name, globals_, nonlocals_)
        renamer.visit(target_func)
        func_name = getattr(target_func, 'name', None)
        updated_lines: List[int] = []
        if isinstance(func_name, str) and func_name:
            try:
                sync = ParamRenameMutator.CallKeywordSync(func_name, old_name, new_name)
                sync.visit(tree)
                updated_lines = sync.updated_lines
            except Exception:
                updated_lines = []
        first_line_candidates = [renamer.first_renamed_lineno or getattr(target_func, 'lineno', None)] + (updated_lines[:1] if updated_lines else [])
        first_line = next((ln for ln in first_line_candidates if isinstance(ln, int)), None)
        extra = f"; synchronized call keyword {old_name} -> {new_name}" if updated_lines else ""
        ctx.record_mutation(
            self.name,
            f"Line {first_line or 'unknown'}: Renamed function parameter {old_name} -> {new_name}{extra}",
            first_line
        )
        return True

class KeywordArgValueMutator(MutationOperator):
    """Keyword argument value mutator.
    When dependencies match keyword.arg (e.g., vip), prefer applying small value changes to that keyword (boolean flip, numeric tweak).
    This is a non-renaming operator to demonstrate dependency-driven value mutations.
    """
    def __init__(self):
        super().__init__("KeywordArgValueMutator", weight=1.2)
        self.candidates: List[Tuple[ast.Call, ast.keyword]] = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        self.candidates = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in getattr(node, 'keywords', []) or []:
                    # Collect only constant values amenable to small changes (bool/int/float)
                    val = getattr(kw, 'value', None)
                    if isinstance(val, ast.Constant) and isinstance(val.value, (bool, int, float)) and isinstance(kw.arg, str):
                        self.candidates.append((node, kw))
        return len(self.candidates) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        if not self.can_apply(tree):
            return False
        deps = set(getattr(ctx, 'priority_dependencies', set()) or set())
        coverage_lines: Set[int] = set(getattr(ctx, 'coverage_info', set()) or set())
        
        # Dependency-priority filtering
        pref = []
        if deps:
            for call, kw in self.candidates:
                if MutationOperator.match_dependencies(kw, deps) or MutationOperator.match_dependencies(call, deps):
                    pref.append((call, kw))
        cands = pref if pref else self.candidates
        
        def covered_first(c: List[Tuple[ast.Call, ast.keyword]]):
            if coverage_lines:
                covered = [(call, kw) for (call, kw) in c if isinstance(getattr(call, 'lineno', None), int) and call.lineno in coverage_lines]
                if covered:
                    return covered
            return c
        cands = covered_first(cands)
        
        call, kw = ctx.random.choice(cands)
        val = kw.value
        old_desc = None
        if isinstance(val, ast.Constant) and isinstance(val.value, bool):
            old_desc = str(val.value)
            val.value = not val.value
        elif isinstance(val, ast.Constant) and isinstance(val.value, int):
            old_desc = str(val.value)
            delta = ctx.random.choice([-1, 1])
            val.value = val.value + delta
        elif isinstance(val, ast.Constant) and isinstance(val.value, float):
            old_desc = str(val.value)
            delta = ctx.random.choice([-0.1, 0.1])
            val.value = round(val.value + delta, 3)
        else:
            return False
        
        ln = getattr(call, 'lineno', None)
        ctx.record_mutation(
            self.name,
            f"Line {ln or 'unknown'}: Changed keyword argument value {kw.arg} = {old_desc} -> {ast.unparse(kw.value)}",
            ln
        )
        return True


class AttributeRenameMutator(MutationOperator):
    """Attribute renaming mutator.
    When Attribute.attr matches the dependency list, prefer renaming the attribute.
    For compatibility: within a resolvable function scope, consistently rename the same attribute name on the same base variable; otherwise only rewrite the target node.
    """
    def __init__(self):
        super().__init__("AttributeRenameMutator")
        self.candidates: List[ast.Attribute] = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        self.candidates = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.attr, str):
                if not node.attr.startswith('__'):
                    self.candidates.append(node)
        return len(self.candidates) > 0
    
    @staticmethod
    def _find_enclosing_function(tree: ast.AST, target: ast.AST) -> Optional[ast.AST]:
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            for n in ast.walk(fn):
                if n is target:
                    return fn
        return None
    
    class FunctionAttributeRenamer(ast.NodeTransformer):
        def __init__(self, target_func: ast.AST, base_name: Optional[str], old: str, new: str):
            self.target_func = target_func
            self.base_name = base_name
            self.old = old
            self.new = new
            self.first_renamed_line: Optional[int] = None
        
        def visit_FunctionDef(self, node: ast.FunctionDef):
            if node is not self.target_func:
                return node
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
            if node is not self.target_func:
                return node
            node.body = [self.visit(stmt) for stmt in node.body]
            return node
        def visit_Attribute(self, node: ast.Attribute):
            try:
                base_ok = True
                if self.base_name and isinstance(node.value, ast.Name):
                    base_ok = (node.value.id == self.base_name)
                if base_ok and node.attr == self.old:
                    node.attr = self.new
                    if self.first_renamed_line is None and hasattr(node, 'lineno'):
                        self.first_renamed_line = node.lineno
            except Exception:
                pass
            return node
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        if not self.can_apply(tree):
            return False
        deps = set(getattr(ctx, 'priority_dependencies', set()) or set())
        coverage_lines: Set[int] = set(getattr(ctx, 'coverage_info', set()) or set())
        
        pref = []
        if deps:
            for attr in self.candidates:
                if MutationOperator.match_dependencies(attr, deps):
                    pref.append(attr)
        cands = pref if pref else self.candidates
        
        def covered_first(c: List[ast.Attribute]):
            if coverage_lines:
                covered = [a for a in c if isinstance(getattr(a, 'lineno', None), int) and a.lineno in coverage_lines]
                if covered:
                    return covered
            return c
        cands = covered_first(cands)
        
        target = ctx.random.choice(cands)
        old = target.attr
        new = f"mutated_{old}_{ctx.random.randint(1000, 9999)}"
        
        # Prefer consistent renaming within the function scope
        base_name = target.value.id if isinstance(target.value, ast.Name) else None
        fn = self._find_enclosing_function(tree, target)
        first_line = getattr(target, 'lineno', None)
        if fn:
            try:
                ren = AttributeRenameMutator.FunctionAttributeRenamer(fn, base_name, old, new)
                ren.visit(fn)
                if isinstance(ren.first_renamed_line, int):
                    first_line = ren.first_renamed_line
            except Exception:
                # Fallback to rewriting only the target node
                target.attr = new
        else:
            target.attr = new
        
        ctx.record_mutation(
            self.name,
            f"Line {first_line or 'unknown'}: Renamed attribute {old} -> {new}",
            first_line
        )
        return True


class FunctionRenameMutator(MutationOperator):
    """Function name renaming mutator.
    When dependencies match the function name or its parameter names, prefer renaming the function and synchronizing direct calls within the same file (Name/Attribute directly resolvable).
    """
    def __init__(self):
        super().__init__("FunctionRenameMutator")
        self.candidates: List[ast.AST] = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        self.candidates = []
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            name = getattr(fn, 'name', '')
            if isinstance(name, str) and name and not name.startswith('__'):
                self.candidates.append(fn)
        return len(self.candidates) > 0
    
    @staticmethod
    def _func_has_param_hit(fn: ast.AST, deps: Set[str]) -> bool:
        try:
            if not deps:
                return False
            deps_norm = {MutationOperator._normalize_dep(d) for d in deps}
            args = getattr(fn, 'args', None)
            if not isinstance(args, ast.arguments):
                return False
            for a in getattr(args, 'posonlyargs', []) + getattr(args, 'args', []) + getattr(args, 'kwonlyargs', []):
                if MutationOperator._normalize_dep(getattr(a, 'arg', '')) in deps_norm:
                    return True
            for extra in [getattr(args, 'vararg', None), getattr(args, 'kwarg', None)]:
                if extra and MutationOperator._normalize_dep(getattr(extra, 'arg', '')) in deps_norm:
                    return True
            return False
        except Exception:
            return False
    
    class CallFunctionNameSync(ast.NodeTransformer):
        def __init__(self, old: str, new: str):
            self.old = old
            self.new = new
            self.updated_lines: List[int] = []
        def visit_Call(self, node: ast.Call):
            try:
                if isinstance(node.func, ast.Name) and node.func.id == self.old:
                    node.func.id = self.new
                    if hasattr(node, 'lineno') and isinstance(node.lineno, int):
                        self.updated_lines.append(node.lineno)
                elif isinstance(node.func, ast.Attribute) and getattr(node.func, 'attr', None) == self.old:
                    node.func.attr = self.new
                    if hasattr(node, 'lineno') and isinstance(node.lineno, int):
                        self.updated_lines.append(node.lineno)
            except Exception:
                pass
            self.generic_visit(node)
            return node
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        if not self.can_apply(tree):
            return False
        deps = set(getattr(ctx, 'priority_dependencies', set()) or set())
        coverage_lines: Set[int] = set(getattr(ctx, 'coverage_info', set()) or set())
        
        pref: List[ast.AST] = []
        if deps:
            for fn in self.candidates:
                fname = getattr(fn, 'name', '')
                if MutationOperator._normalize_dep(fname) in {MutationOperator._normalize_dep(d) for d in deps}:
                    pref.append(fn)
                elif FunctionRenameMutator._func_has_param_hit(fn, deps):
                    pref.append(fn)
        cands = pref if pref else self.candidates
        
        def covered_first(c: List[ast.AST]):
            if coverage_lines:
                covered = [fn for fn in c if any(isinstance(getattr(n, 'lineno', None), int) and getattr(n, 'lineno', None) in coverage_lines for n in ast.walk(fn))]
                if covered:
                    return covered
            return c
        cands = covered_first(cands)
        
        target_fn = ctx.random.choice(cands)
        old = getattr(target_fn, 'name', '')
        new = f"mutated_{old}_{ctx.random.randint(1000, 9999)}"
        
        # Rename definition
        target_fn.name = new
        
        # Synchronize calls within the same file
        try:
            sync = FunctionRenameMutator.CallFunctionNameSync(old, new)
            sync.visit(tree)
            updated_lines = sync.updated_lines
        except Exception:
            updated_lines = []
        
        first_line = getattr(target_fn, 'lineno', None)
        extra = f"; synchronized calls {old} -> {new}" if updated_lines else ""
        ctx.record_mutation(
            self.name,
            f"Line {first_line or 'unknown'}: Renamed function name {old} -> {new}{extra}",
            first_line
        )
        return True


class StatementDeletionMutator(MutationOperator):
    """Statement deletion mutator."""
    
    def __init__(self):
        super().__init__("StatementDeletionMutator")
        self.deletable_statements = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are statements that can be deleted."""
        self.deletable_statements = []
        
        for node in ast.walk(tree):
            if hasattr(node, 'body') and isinstance(node.body, list):
                for i, stmt in enumerate(node.body):
                    # Delete only non-critical statements (avoid removing function/class definitions, etc.)
                    if isinstance(stmt, (ast.Assign, ast.AugAssign, ast.Expr)):
                        self.deletable_statements.append((node, i, stmt))
        
        return len(self.deletable_statements) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Delete a statement."""
        if not self.can_apply(tree):
            return False
        
        # Randomly select a statement to delete
        parent_node, stmt_index, stmt = ctx.random.choice(self.deletable_statements)
        
        # Delete the statement
        del parent_node.body[stmt_index]
        
        # Record mutation
        stmt_type = type(stmt).__name__
        stmt_line = getattr(stmt, 'lineno', None)
        ctx.record_mutation(
            self.name,
            f"Line {stmt_line or 'unknown'}: Deleted statement {stmt_type}",
            stmt_line
        )
        
        return True


class BooleanConditionFlipMutator(MutationOperator):
    """Condition flip mutator - invert boolean conditions."""
    
    def __init__(self):
        super().__init__("BooleanConditionFlipMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are boolean conditions that can be flipped."""
        self.target_nodes = []
        for node in ast.walk(tree):
            # Find conditions in if/while statements
            if isinstance(node, (ast.If, ast.While)):
                self.target_nodes.append(node)
            # Find boolean operations
            elif isinstance(node, ast.BoolOp):
                self.target_nodes.append(node)
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Flip a boolean condition."""
        if not self.can_apply(tree):
            return False
        
        target_node = ctx.random.choice(self.target_nodes)
        
        if isinstance(target_node, (ast.If, ast.While)):
            # Flip condition: condition -> not condition
            original_test = target_node.test
            target_node.test = ast.UnaryOp(op=ast.Not(), operand=original_test)
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Flipped condition {type(target_node).__name__}",
                node_line
            )
        elif isinstance(target_node, ast.BoolOp):
            # Flip boolean operator: and <-> or
            if isinstance(target_node.op, ast.And):
                target_node.op = ast.Or()
                op_change = "And -> Or"
            elif isinstance(target_node.op, ast.Or):
                target_node.op = ast.And()
                op_change = "Or -> And"
            else:
                return False
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Flipped boolean operator {op_change}",
                node_line
            )
        
        return True


class LoopBoundaryMutator(MutationOperator):
    """Loop boundary mutation operator - alter loop boundary conditions."""
    
    def __init__(self):
        super().__init__("LoopBoundaryMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are loop boundaries that can be modified."""
        self.target_nodes = []
        for node in ast.walk(tree):
            # Look for range() calls in for-loops
            if isinstance(node, ast.For) and isinstance(node.iter, ast.Call):
                if (isinstance(node.iter.func, ast.Name) and 
                    node.iter.func.id == 'range'):
                    self.target_nodes.append(node.iter)
            # Look for comparison conditions in while-loops
            elif isinstance(node, ast.While) and isinstance(node.test, ast.Compare):
                self.target_nodes.append(node.test)
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Modify loop boundary."""
        if not self.can_apply(tree):
            return False
        
        target_node = ctx.random.choice(self.target_nodes)
        
        if isinstance(target_node, ast.Call):  # range() call
            # Modify parameters of range()
            if len(target_node.args) >= 1:
                # Get the last argument (upper bound)
                last_arg = target_node.args[-1]
                if isinstance(last_arg, ast.Constant) and isinstance(last_arg.value, int):
                    old_value = last_arg.value
                    # Randomly +/- 1
                    delta = ctx.random.choice([-1, 1])
                    new_value = max(0, old_value + delta)  # ensure non-negative
                    last_arg.value = new_value
                    
                    node_line = getattr(target_node, 'lineno', None)
                    ctx.record_mutation(
                        self.name,
                        f"Line {node_line or 'unknown'}: Modified range boundary {old_value} -> {new_value}",
                        node_line
                    )
                    return True
        
        elif isinstance(target_node, ast.Compare):  # while condition
            # Modify comparison value
            if target_node.ops and len(target_node.comparators) >= 1:
                comparator = target_node.comparators[0]
                if isinstance(comparator, ast.Constant) and isinstance(comparator.value, int):
                    old_value = comparator.value
                    delta = ctx.random.choice([-1, 1])
                    new_value = old_value + delta
                    comparator.value = new_value
                    
                    node_line = getattr(target_node, 'lineno', None)
                    ctx.record_mutation(
                        self.name,
                        f"Line {node_line or 'unknown'}: Modified while boundary value {old_value} -> {new_value}",
                        node_line
                    )
                    return True
        
        return False


class FunctionCallParameterMutator(MutationOperator):
    """Function-call parameter mutation operator - modify function call arguments."""
    
    def __init__(self):
        super().__init__("FunctionCallParameterMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are function calls that can be modified."""
        self.target_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and len(node.args) >= 2:
                # Only handle calls with multiple positional arguments
                self.target_nodes.append(node)
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Modify function call arguments."""
        if not self.can_apply(tree):
            return False
        
        target_node = ctx.random.choice(self.target_nodes)
        
        # Randomly choose mutation type
        mutation_type = ctx.random.choice(['swap', 'duplicate', 'remove'])
        
        if mutation_type == 'swap' and len(target_node.args) >= 2:
            # Swap two argument positions
            i, j = ctx.random.sample(range(len(target_node.args)), 2)
            target_node.args[i], target_node.args[j] = target_node.args[j], target_node.args[i]
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Swapped function argument positions {i} <-> {j}",
                node_line
            )
            return True
        
        elif mutation_type == 'duplicate' and len(target_node.args) >= 1:
            # Duplicate one argument
            idx = ctx.random.randint(0, len(target_node.args) - 1)
            duplicated_arg = copy.deepcopy(target_node.args[idx])
            target_node.args.append(duplicated_arg)
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Duplicated function argument {idx}",
                node_line
            )
            return True
        
        elif mutation_type == 'remove' and len(target_node.args) >= 2:
            # Remove one argument (keep at least one)
            idx = ctx.random.randint(0, len(target_node.args) - 1)
            removed_arg = target_node.args.pop(idx)
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Removed function argument {idx}",
                node_line
            )
            return True
        
        return False


class DataStructureMutator(MutationOperator):
    """Data structure mutation operator - change data structure types."""
    
    def __init__(self):
        super().__init__("DataStructureMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether there are data structures that can be mutated."""
        self.target_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
                self.target_nodes.append(node)
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Mutate data structure types."""
        if not self.can_apply(tree):
            return False
        
        target_node = ctx.random.choice(self.target_nodes)
        old_type = type(target_node).__name__
        
        # Find parent to replace
        parent_node = None
        parent_field = None
        parent_index = None
        
        for parent in ast.walk(tree):
            for field, value in ast.iter_fields(parent):
                if value is target_node:
                    parent_node = parent
                    parent_field = field
                    break
                elif isinstance(value, list):
                    for i, item in enumerate(value):
                        if item is target_node:
                            parent_node = parent
                            parent_field = field
                            parent_index = i
                            break
        
        if parent_node is None:
            return False
        
        new_node = None
        new_type = None
        
        if isinstance(target_node, ast.List):
            # List -> Tuple; type guard: if the list is assigned to a variable and later there are calls to mutable list methods (append/extend/insert/pop/remove/clear/sort), skip to avoid incompatibility
            guard_methods = {'append', 'extend', 'insert', 'pop', 'remove', 'clear', 'sort'}
            try:
                if isinstance(parent_node, ast.Assign) and getattr(parent_node, 'value', None) is target_node:
                    lhs_names = set()
                    for t in getattr(parent_node, 'targets', []) or []:
                        for sub in ast.walk(t):
                            if isinstance(sub, ast.Name):
                                lhs_names.add(sub.id)
                    assign_line = getattr(parent_node, 'lineno', None)
                    for call in ast.walk(tree):
                        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
                            if getattr(call.func, 'attr', None) in guard_methods and isinstance(call.func.value, ast.Name):
                                if call.func.value.id in lhs_names:
                                    # Rough line-based heuristic to detect "later usage"; does not guarantee inter-scope semantics, but filters common incompatibilities
                                    if assign_line is None or (hasattr(call, 'lineno') and isinstance(call.lineno, int) and call.lineno >= assign_line):
                                        return False
            except Exception:
                pass
            new_node = ast.Tuple(elts=target_node.elts, ctx=target_node.ctx)
            new_type = "Tuple"
        elif isinstance(target_node, ast.Tuple):
            # Tuple -> List
            new_node = ast.List(elts=target_node.elts, ctx=target_node.ctx)
            new_type = "List"
        elif isinstance(target_node, ast.Set):
            # Set -> List
            new_node = ast.List(elts=target_node.elts, ctx=ast.Load())
            new_type = "List"
        elif isinstance(target_node, ast.Dict):
            # Swap dict keys and values (when possible)
            if len(target_node.keys) == len(target_node.values) and len(target_node.keys) > 0:
                # Swap key/value
                target_node.keys, target_node.values = target_node.values, target_node.keys
                
                node_line = getattr(target_node, 'lineno', None)
                ctx.record_mutation(
                    self.name,
                    f"Line {node_line or 'unknown'}: Swapped dict keys and values",
                    node_line
                )
                return True
        
        if new_node is not None:
            # Replace the node
            if parent_index is not None:
                getattr(parent_node, parent_field)[parent_index] = new_node
            else:
                setattr(parent_node, parent_field, new_node)
            
            node_line = getattr(target_node, 'lineno', None)
            ctx.record_mutation(
                self.name,
                f"Line {node_line or 'unknown'}: Converted data structure {old_type} -> {new_type}",
                node_line
            )
        return True


class CodeValidator:
    """Code validity validator."""
    
    @staticmethod
    def validate_syntax(code: str) -> Tuple[bool, Optional[str]]:
        """Validate syntax.
        
        Returns:
            Tuple[bool, Optional[str]]: (is_valid, error_message)
        """
        try:
            ast.parse(code)
            return True, None
        except SyntaxError as e:
            return False, f"Syntax error: {e}"
        except Exception as e:
            return False, f"Parsing error: {e}"
    
    @staticmethod
    def validate_semantics(code: str) -> Tuple[bool, List[str]]:
        """Validate semantics.
        
        Returns:
            Tuple[bool, List[str]]: (is_valid, error_list)
        """
        try:
            tree = ast.parse(code)
            validator = SemanticValidator()
            errors = validator.validate(tree)
            return len(errors) == 0, errors
        except Exception as e:
            return False, [f"Semantic validation failed: {e}"]
    
    @staticmethod
    def validate_execution(code: str, timeout: int = 5) -> Tuple[bool, Optional[str]]:
        """Validate execution in a restricted environment.
        
        Args:
            code: Code string
            timeout: Timeout in seconds
            
        Returns:
            Tuple[bool, Optional[str]]: (is_executable, error_message)
        """
        try:
            # Create a restricted execution environment
            restricted_globals = {
                '__name__': '__main__',
                '__package__': None,
                '__spec__': None,
                '__doc__': None,
                '__builtins__': {
                    'print': print,
                    'len': len,
                    'range': range,
                    'str': str,
                    'int': int,
                    'float': float,
                    'list': list,
                    'dict': dict,
                    'tuple': tuple,
                    'set': set,
                }
            }
            
            # Capture output
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            
            try:
                sys.stdout = io.StringIO()
                sys.stderr = io.StringIO()
                
                # Compile and execute code
                compiled_code = compile(code, '<string>', 'exec')
                exec(compiled_code, restricted_globals)
                
                return True, None
                
            finally:
                sys.stdout = old_stdout
                sys.stderr = old_stderr
                
        except NameError as e:
            return False, f"Undefined variable or function: {e}"
        except TypeError as e:
            return False, f"Type error: {e}"
        except Exception as e:
            return False, f"Execution error: {e}"


class SemanticValidator(ast.NodeVisitor):
    """Semantic validator."""
    
    def __init__(self):
        self.errors = []
        self.defined_vars = set()
        self.defined_funcs = set()
        self.used_vars = set()
        self.used_funcs = set()
        self.scope_stack = [set()]  # Scope stack
        self.current_function = None  # Current function name
    
    def validate(self, tree: ast.AST) -> List[str]:
        """Validate the AST tree."""
        self.errors = []
        self.defined_vars = set()
        self.defined_funcs = set()
        self.used_vars = set()
        self.used_funcs = set()
        self.scope_stack = [set()]
        self.current_function = None
        
        # First pass: collect all function and class definitions
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                self.defined_funcs.add(node.name)
            elif isinstance(node, ast.ClassDef):
                # Class names can also appear as constructor calls
                self.defined_funcs.add(node.name)
        
        # Second pass: check variable and function usage
        self.visit(tree)
        
        # Builtins - full Python builtins list
        import builtins as python_builtins
        builtin_functions = {
            name for name in dir(python_builtins) 
            if not name.startswith('_') and callable(getattr(python_builtins, name, None))
        }
        
        # Common builtin constants
        builtin_constants = {
            'True', 'False', 'None', 'Ellipsis', 'NotImplemented'
        }
        
        # Merge all builtin identifiers (including Python runtime implicit globals)
        builtins = (builtin_functions | builtin_constants | DEFAULT_PY_GLOBALS)
        
        # Check undefined variables (exclude function parameters and locals)
        all_defined_vars = self.defined_vars.copy()
        # Merge variables from all scopes
        for scope in self.scope_stack:
            all_defined_vars.update(scope)
        
        undefined_vars = self.used_vars - all_defined_vars - builtins
        for var in undefined_vars:
            # Check if a function name is mistakenly treated as a variable
            if var not in self.defined_funcs:
                # If the variable starts with "mutated_", it may be a renamed variable.
                # Check for existence of the original variable name.
                if var.startswith('mutated_') and '_' in var:
                    # Extract original name (format: mutated_originalname_xxxx)
                    parts = var.split('_')
                    if len(parts) >= 3:
                        original_name = parts[1]
                        # If original name exists, treat the renamed variable as valid
                        if original_name in all_defined_vars or original_name in builtins:
                            continue
                self.errors.append(f"Undefined variable: {var}")
        
        # Check undefined functions
        undefined_funcs = self.used_funcs - self.defined_funcs - builtins
        for func in undefined_funcs:
            # If the function starts with "mutated_", it may be a renamed function
            if func.startswith('mutated_') and '_' in func:
                # Extract original name (format: mutated_originalname_xxxx)
                parts = func.split('_')
                if len(parts) >= 3:
                    original_name = parts[1]
                    # If original function exists, treat as valid
                    if original_name in self.defined_funcs or original_name in builtins:
                        continue
            self.errors.append(f"Undefined function: {func}")
        
        return self.errors
    
    def visit_FunctionDef(self, node):
        """Visit function definition."""
        old_function = self.current_function
        self.current_function = node.name
        
        # Enter a new scope
        self.scope_stack.append(set())
        
        # Add parameters to current scope and global defined variables
        for arg in node.args.args:
            self.scope_stack[-1].add(arg.arg)
            self.defined_vars.add(arg.arg)  # Parameters count as defined variables
        
        # Visit function body
        self.generic_visit(node)
        
        # Exit scope
        self.scope_stack.pop()
        self.current_function = old_function
    
    def visit_ClassDef(self, node):
        """Visit class definition."""
        # Enter a new scope
        self.scope_stack.append(set())
        
        # Visit class body
        self.generic_visit(node)
        
        # Exit scope
        self.scope_stack.pop()
    
    def visit_Name(self, node):
        """Visit variable name."""
        if isinstance(node.ctx, ast.Store):
            # Variable assignment
            self.defined_vars.add(node.id)
            # Add to current scope
            if self.scope_stack:
                self.scope_stack[-1].add(node.id)
        elif isinstance(node.ctx, ast.Load):
            # Variable usage — but function names in calls will be handled in visit_Call
            self.used_vars.add(node.id)
    
    def visit_Call(self, node):
        """Visit function call."""
        if isinstance(node.func, ast.Name):
            # Function call: remove function name from used_vars
            func_name = node.func.id
            self.used_funcs.add(func_name)
            # Remove from variable usage (it is not a variable)
            if func_name in self.used_vars:
                self.used_vars.discard(func_name)
        
        # Continue visiting arguments
        for arg in node.args:
            self.visit(arg)
        for keyword in node.keywords:
            self.visit(keyword.value)


class CoverageGuidedStrategy:
    """Coverage-guided mutation strategy (based on line numbers).
    Use executed_lines (a set) to prioritize nodes/functions located on executed lines.
    """

    def __init__(self, coverage_data: Optional[Dict] = None):
        # Expect coverage_data like {"executed_lines": set([...])}
        lines = set()
        if coverage_data and isinstance(coverage_data, dict):
            raw = coverage_data.get("executed_lines")
            if isinstance(raw, (set, list)):
                lines = set(raw)
        self.executed_lines: Set[int] = lines

    def _node_lineno_in_coverage(self, node: ast.AST) -> bool:
        ln = getattr(node, "lineno", None)
        return isinstance(ln, int) and ln in self.executed_lines

    def _function_body_has_coverage(self, func: ast.AST) -> bool:
        for n in ast.walk(func):
            ln = getattr(n, "lineno", None)
            if isinstance(ln, int) and ln in self.executed_lines:
                return True
        return False

    def prioritize_operators(self, operators: List[MutationOperator], tree: ast.AST) -> List[MutationOperator]:
        """Prioritize mutation operators using coverage information. Prefer operators whose target nodes/functions intersect executed_lines."""
        operator_scores: List[Tuple[MutationOperator, float]] = []
        for op in operators:
            if not op.can_apply(tree):
                continue
            score = float(op.weight)

            # For operators with target_nodes: count targets located on executed lines
            if hasattr(op, 'target_nodes') and isinstance(getattr(op, 'target_nodes'), list):
                covered_targets = 0
                for n in getattr(op, 'target_nodes'):
                    try:
                        if self._node_lineno_in_coverage(n):
                            covered_targets += 1
                    except Exception:
                        pass
                if covered_targets > 0:
                    score *= (1.0 + covered_targets * 0.5)

            # For VariableRenameMutator: boost if candidate function bodies have coverage
            from_types = (VariableRenameMutator, ParamRenameMutator)
            if isinstance(op, from_types):
                try:
                    covered_funcs = 0
                    for fn, _name in op.candidates:
                        if self._function_body_has_coverage(fn):
                            covered_funcs += 1
                    if covered_funcs > 0:
                        score *= (1.0 + covered_funcs * 0.5)
                except Exception:
                    pass

            operator_scores.append((op, score))

        operator_scores.sort(key=lambda x: x[1], reverse=True)
        return [op for op, _ in operator_scores]


class DependencyGuidedStrategy:
    """Dependency-guided mutation strategy (prefer operators that match user-defined dependencies).
    Users pass a dependency list via CLI/API (function/variable/attribute names, etc.). When a match exists, only those operators are selected for the step; otherwise fallback to the original strategy.
    """

    def __init__(self, dependencies: Optional[List[str]] = None):
        deps: Set[str] = set()
        if dependencies:
            for d in dependencies:
                if isinstance(d, str):
                    s = d.strip().lower()
                    if s:
                        deps.add(s)
        self.dependencies: Set[str] = deps

    @staticmethod
    def _normalize(s: str) -> str:
        return str(s).strip().lower()

    def _node_matches_deps(self, node: ast.AST) -> bool:
        try:
            return MutationOperator.match_dependencies(node, self.dependencies)
        except Exception:
            return False

    def _operator_has_dep_affinity(self, op: MutationOperator, tree: ast.AST) -> bool:
        # Ensure can_apply to populate target_nodes/candidates
        if hasattr(op, 'can_apply') and not op.can_apply(tree):
            return False
        # Operators with target_nodes
        if hasattr(op, 'target_nodes') and isinstance(getattr(op, 'target_nodes'), list):
            for n in getattr(op, 'target_nodes'):
                if MutationOperator.match_dependencies(n, self.dependencies):
                    return True
                # Dependency hit enhancement: parent Assign left-value affinity (for data structure literals only)
                if isinstance(op, DataStructureMutator):
                    try:
                        for parent in ast.walk(tree):
                            if isinstance(parent, ast.Assign) and getattr(parent, 'value', None) is n:
                                # Collect left-hand-side names (support unpacking/multiple targets)
                                lhs_ids: Set[str] = set()
                                for t in getattr(parent, 'targets', []) or []:
                                    for sub in ast.walk(t):
                                        if isinstance(sub, ast.Name):
                                            lhs_ids.add(MutationOperator._normalize_dep(sub.id))
                                if any(id_ in self.dependencies for id_ in lhs_ids):
                                    return True
                    except Exception:
                        pass
        # Generic: operators with candidates (candidates may be nodes or node tuples)
        if hasattr(op, 'candidates') and isinstance(getattr(op, 'candidates'), list):
            try:
                for c in getattr(op, 'candidates'):
                    nodes = []
                    if isinstance(c, ast.AST):
                        nodes.append(c)
                    elif isinstance(c, (tuple, list)):
                        for part in c:
                            if isinstance(part, ast.AST):
                                nodes.append(part)
                    for n in nodes:
                        if MutationOperator.match_dependencies(n, self.dependencies):
                            return True
            except Exception:
                pass
        # VariableRenameMutator candidates (function name/variable name)
        if isinstance(op, VariableRenameMutator):
            try:
                for fn, name in op.candidates:
                    if MutationOperator._normalize_dep(name) in self.dependencies:
                        return True
                    fn_name = getattr(fn, 'name', '')
                    if isinstance(fn_name, str) and MutationOperator._normalize_dep(fn_name) in self.dependencies:
                        return True
            except Exception:
                pass
        # ParamRenameMutator candidates (function name/parameter name)
        if isinstance(op, ParamRenameMutator):
            try:
                for fn, name in op.candidates:
                    if MutationOperator._normalize_dep(name) in self.dependencies:
                        return True
                    fn_name = getattr(fn, 'name', '')
                    if isinstance(fn_name, str) and MutationOperator._normalize_dep(fn_name) in self.dependencies:
                        return True
            except Exception:
                pass
        return False

    def prioritize_operators(self, operators: List[MutationOperator], tree: ast.AST) -> List[MutationOperator]:
        if not self.dependencies:
            return operators
        dep_ops: List[MutationOperator] = []
        for op in operators:
            try:
                if self._operator_has_dep_affinity(op, tree):
                    dep_ops.append(op)
            except Exception:
                continue
        # When dependency hits exist, return only those operators to implement "try dependency-first mutations"
        return dep_ops if dep_ops else operators


class SemanticAwareStrategy:
    """Semantic-aware mutation strategy."""
    
    def __init__(self):
        self.semantic_analyzer = SemanticAnalyzer()
    
    def select_meaningful_mutations(self, operators: List[MutationOperator], tree: ast.AST, 
                                  ctx: MutationContext) -> List[MutationOperator]:
        """Select mutations that are semantically meaningful."""
        # Analyze code semantics
        semantic_info = self.semantic_analyzer.analyze(tree)
        
        meaningful_ops = []
        for op in operators:
            if op.can_apply(tree):
                meaningfulness = self._assess_meaningfulness(op, semantic_info, tree)
                if meaningfulness > 0.3:  # threshold
                    meaningful_ops.append(op)
        
        return meaningful_ops
    
    def _assess_meaningfulness(self, operator: MutationOperator, semantic_info: Dict, tree: ast.AST) -> float:
        """Assess semantic meaningfulness of a mutation."""
        base_score = 0.5
        
        # Adjust score based on operator type and code features
        if isinstance(operator, ArithmeticOperatorMutator):
            # If numeric computations exist, arithmetic mutations are more meaningful
            if semantic_info.get('has_arithmetic', False):
                base_score += 0.3
        
        elif isinstance(operator, BooleanConditionFlipMutator):
            # If conditional statements exist, condition flips are more meaningful
            if semantic_info.get('has_conditionals', False):
                base_score += 0.4
        
        elif isinstance(operator, LoopBoundaryMutator):
            # If loops exist, boundary mutations are more meaningful
            if semantic_info.get('has_loops', False):
                base_score += 0.3
        
        return min(1.0, base_score)


class SemanticAnalyzer:
    """Semantic analyzer."""
    
    def analyze(self, tree: ast.AST) -> Dict[str, Any]:
        """Analyze semantic features of code."""
        analyzer = SemanticVisitor()
        analyzer.visit(tree)
        return analyzer.get_analysis_result()


class SemanticVisitor(ast.NodeVisitor):
    """Semantic visitor."""
    
    def __init__(self):
        self.has_arithmetic = False
        self.has_conditionals = False
        self.has_loops = False
        self.has_functions = False
        self.has_classes = False
        self.complexity_score = 0
    
    def visit_BinOp(self, node):
        """Visit binary operations."""
        if isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            self.has_arithmetic = True
            self.complexity_score += 1
        self.generic_visit(node)
    
    def visit_If(self, node):
        """Visit if statements."""
        self.has_conditionals = True
        self.complexity_score += 2
        self.generic_visit(node)
    
    def visit_For(self, node):
        """Visit for-loops."""
        self.has_loops = True
        self.complexity_score += 3
        self.generic_visit(node)
    
    def visit_While(self, node):
        """Visit while-loops."""
        self.has_loops = True
        self.complexity_score += 3
        self.generic_visit(node)
    
    def visit_FunctionDef(self, node):
        """Visit function definitions."""
        self.has_functions = True
        self.complexity_score += 2
        self.generic_visit(node)
    
    def visit_ClassDef(self, node):
        """Visit class definitions."""
        self.has_classes = True
        self.complexity_score += 4
        self.generic_visit(node)
    
    def get_analysis_result(self) -> Dict[str, Any]:
        """Get analysis result."""
        return {
            'has_arithmetic': self.has_arithmetic,
            'has_conditionals': self.has_conditionals,
            'has_loops': self.has_loops,
            'has_functions': self.has_functions,
            'has_classes': self.has_classes,
            'complexity_score': self.complexity_score
        }
        
        return False


class ComparisonOperatorMutator(MutationOperator):
    """Comparison operator replacement mutator."""
    
    OPERATOR_MAP = {
        ast.Eq: [ast.NotEq, ast.Lt, ast.Gt],
        ast.NotEq: [ast.Eq, ast.Lt, ast.Gt],
        ast.Lt: [ast.Gt, ast.LtE, ast.GtE],
        ast.Gt: [ast.Lt, ast.LtE, ast.GtE],
        ast.LtE: [ast.GtE, ast.Lt, ast.Gt],
        ast.GtE: [ast.LtE, ast.Lt, ast.Gt],
    }
    
    def __init__(self):
        super().__init__("ComparisonOperatorMutator")
        self.target_nodes = []
    
    def can_apply(self, tree: ast.AST) -> bool:
        """Check whether comparison operators exist that can be mutated."""
        self.target_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                for op in node.ops:
                    if type(op) in self.OPERATOR_MAP:
                        self.target_nodes.append((node, op))
        return len(self.target_nodes) > 0
    
    def apply(self, tree: ast.AST, ctx: MutationContext) -> bool:
        """Replace a comparison operator."""
        if not self.can_apply(tree):
            return False
        
        # Randomly pick a target node
        compare_node, old_op = ctx.random.choice(self.target_nodes)
        old_op_type = type(old_op)
        
        # Randomly select a replacement operator
        new_op_class = ctx.random.choice(self.OPERATOR_MAP[old_op_type])
        
        # Replace operator
        for i, op in enumerate(compare_node.ops):
            if op is old_op:
                compare_node.ops[i] = new_op_class()
                break
        
        # Record mutation
        node_line = getattr(compare_node, 'lineno', None)
        ctx.record_mutation(
            self.name,
            f"Line {node_line or 'unknown'}: Replaced comparison operator {old_op_type.__name__} -> {new_op_class.__name__}",
            node_line
        )
        
        return True


@dataclass
class MutationGraph:
    """Mutation graph that manages mutation operators and performs random walks."""
    
    operators: List[MutationOperator] = field(default_factory=list)
    coverage_strategy: Optional[CoverageGuidedStrategy] = field(default=None)
    semantic_strategy: Optional[SemanticAwareStrategy] = field(default=None)
    dependency_strategy: Optional[DependencyGuidedStrategy] = field(default=None)
    enable_validation: bool = field(default=True)
    
    def add_operator(self, operator: MutationOperator):
        """Add a mutation operator."""
        self.operators.append(operator)
    
    def get_applicable_operators(self, tree: ast.AST) -> List[MutationOperator]:
        """Get applicable mutation operators."""
        return [op for op in self.operators if op.can_apply(tree)]
    
    def random_walk(self, tree: ast.AST, steps: int, ctx: MutationContext) -> ast.AST:
        """Perform random-walk mutations.
        
        Args:
            tree: Original AST
            steps: Number of mutation steps
            ctx: Mutation context
            
        Returns:
            Mutated AST
        """
        mutated_tree = copy.deepcopy(tree)
        successful_mutations = 0
        
        for step in range(steps):
            applicable_ops = self.get_applicable_operators(mutated_tree)
            
            if not applicable_ops:
                print(f"Step {step + 1}: No applicable mutation operators, early exit")
                break
            
            # Dependency-guided priority: when dependency hits exist, choose only from those operators
            if self.dependency_strategy:
                applicable_ops = self.dependency_strategy.prioritize_operators(applicable_ops, mutated_tree)
            
            # Apply smart strategies
            if self.coverage_strategy:
                applicable_ops = self.coverage_strategy.prioritize_operators(applicable_ops, mutated_tree)
            
            if self.semantic_strategy:
                applicable_ops = self.semantic_strategy.select_meaningful_mutations(applicable_ops, mutated_tree, ctx)
            
            if not applicable_ops:
                print(f"Step {step + 1}: No operators available after smart strategy filtering")
                continue
            
            # Choose operator by weight
            weights = [op.weight for op in applicable_ops]
            selected_op = ctx.random.choices(applicable_ops, weights=weights)[0]
            
            # Backup before mutation
            backup_tree = copy.deepcopy(mutated_tree) if self.enable_validation else None
            
            # Apply mutation
            success = selected_op.apply(mutated_tree, ctx)
            
            if success and self.enable_validation:
                # Validate mutated code
                mutated_code = ast.unparse(mutated_tree)
                is_valid, error_msg = self._validate_mutation(mutated_code)
                
                if not is_valid:
                    print(f"Step {step + 1}: Mutation invalid ({error_msg}), rolling back")
                    # Roll back
                    mutated_tree = backup_tree
                    # Remove invalid mutation record
                    if ctx.applied_mutations:
                        ctx.applied_mutations.pop()
                        ctx.mutation_count -= 1
                    continue
            
            if success:
                successful_mutations += 1
                print(f"Step {step + 1}: Successfully applied {selected_op.name}")
            else:
                print(f"Step {step + 1}: Mutation operator {selected_op.name} failed to apply")
        
        print(f"Mutation completed: successfully applied {successful_mutations}/{steps} mutations")
        return mutated_tree
    
    def _validate_mutation(self, code: str) -> Tuple[bool, Optional[str]]:
        """Validate the mutated code."""
        # Syntax validation
        syntax_valid, syntax_error = CodeValidator.validate_syntax(code)
        if not syntax_valid:
            return False, f"Syntax error: {syntax_error}"
        
        # Semantic validation
        semantic_valid, semantic_errors = CodeValidator.validate_semantics(code)
        if not semantic_valid:
            return False, f"Semantic error: {'; '.join(semantic_errors[:3])}"  # show first 3 errors
        
        return True, None


def create_default_mutation_graph() -> MutationGraph:
    """Create a default mutation graph."""
    graph = MutationGraph()
    
    # Add default mutation operators
    graph.add_operator(ArithmeticOperatorMutator())
    graph.add_operator(VariableRenameMutator())
    graph.add_operator(ParamRenameMutator())
    graph.add_operator(StatementDeletionMutator())
    graph.add_operator(ComparisonOperatorMutator())
    
    # Add additional mutation operators
    graph.add_operator(BooleanConditionFlipMutator())
    graph.add_operator(LoopBoundaryMutator())
    graph.add_operator(FunctionCallParameterMutator())
    graph.add_operator(DataStructureMutator())
    
    return graph


def mutate_code(source_code: str, steps: int = 3, seed: Optional[int] = None, 
                custom_operators: Optional[List[MutationOperator]] = None,
                validate: bool = False,
                use_coverage_strategy: bool = False,
                use_semantic_strategy: bool = False,
                coverage_data: Optional[Dict] = None,
                priority_dependencies: Optional[List[str]] = None) -> Tuple[str, List[Dict]]:
    """Main API to mutate Python source code.
    
    Args:
        source_code: Source code string
        steps: Number of mutation steps
        seed: Random seed
        custom_operators: List of custom mutation operators
        validate: Enable code validity validation (default: False)
        use_coverage_strategy: Use coverage-guided strategy
        use_semantic_strategy: Use semantic-aware strategy
        coverage_data: Coverage data
        
    Returns:
        Tuple[str, List[Dict]]: (mutated code, mutation records)
    """
    try:
        # Parse source code to AST
        tree = ast.parse(source_code)
        
        # Create mutation context
        ctx = MutationContext(seed)
        # Inject coverage info into context for consumption by operators (e.g., VariableRenameMutator)
        if coverage_data and isinstance(coverage_data, dict):
            lines = coverage_data.get('executed_lines')
            if isinstance(lines, (set, list)):
                ctx.coverage_info = set(lines)
        
        # Inject dependency-guided set (case-insensitive)
        if priority_dependencies:
            try:
                deps_norm = {str(d).strip().lower() for d in priority_dependencies if isinstance(d, str) and d.strip()}
                ctx.priority_dependencies = deps_norm
            except Exception:
                ctx.priority_dependencies = set()

        
        # Create mutation graph
        if custom_operators:
            graph = MutationGraph(enable_validation=validate)
            for op in custom_operators:
                graph.add_operator(op)
        else:
            graph = create_default_mutation_graph()
            graph.enable_validation = validate
        
        # Configure dependency-guided strategy (priority)
        if priority_dependencies:
            graph.dependency_strategy = DependencyGuidedStrategy(priority_dependencies)
        
        # Configure smart strategies
        if use_coverage_strategy:
            graph.coverage_strategy = CoverageGuidedStrategy(coverage_data)
        
        if use_semantic_strategy:
            graph.semantic_strategy = SemanticAwareStrategy()
        
        # Perform mutation
        mutated_tree = graph.random_walk(tree, steps, ctx)
        
        # Unparse AST back to code
        mutated_code = ast.unparse(mutated_tree)
        
        return mutated_code, ctx.applied_mutations
        
    except SyntaxError as e:
        raise ValueError(f"Source code syntax error: {e}")
    except Exception as e:
        raise RuntimeError(f"Error occurred during mutation: {e}")


def mutate_code_with_validation(source_code: str, steps: int = 3, seed: Optional[int] = None,
                               max_attempts: int = 10) -> Tuple[str, List[Dict], Dict[str, Any]]:
    """Code mutation with validity validation.
    
    Args:
        source_code: Source code string
        steps: Number of mutation steps
        seed: Random seed
        max_attempts: Maximum number of attempts
        
    Returns:
        Tuple[str, List[Dict], Dict[str, Any]]: (mutated code, mutation records, validation stats)
    """
    validation_stats = {
        'total_attempts': 0,
        'successful_mutations': 0,
        'syntax_errors': 0,
        'semantic_errors': 0,
        'execution_errors': 0
    }
    
    for attempt in range(max_attempts):
        validation_stats['total_attempts'] += 1
        
        try:
            mutated_code, mutations = mutate_code(
                source_code, steps=steps, seed=seed + attempt if seed else None,
                validate=True
            )
            
            # Additional execution validation
            exec_valid, exec_error = CodeValidator.validate_execution(mutated_code)
            if exec_valid:
                validation_stats['successful_mutations'] = len(mutations)
                return mutated_code, mutations, validation_stats
            else:
                validation_stats['execution_errors'] += 1
                
        except ValueError:
            validation_stats['syntax_errors'] += 1
        except RuntimeError:
            validation_stats['semantic_errors'] += 1
    
    # If all attempts fail, return original code
    return source_code, [], validation_stats


def smart_mutate_code(source_code: str, steps: int = 3, seed: Optional[int] = None,
                     validate: bool = False, coverage_data: Optional[Dict] = None,
                     priority_dependencies: Optional[List[str]] = None) -> Tuple[str, List[Dict]]:
    """Smart code mutation — combining coverage-guided and semantic-aware strategies.
    
    Args:
        source_code: Source code string
        steps: Number of mutation steps
        seed: Random seed
        validate: Enable code validity validation (default: False)
        coverage_data: Coverage data
        
    Returns:
        Tuple[str, List[Dict]]: (mutated code, mutation records)
    """
    return mutate_code(
        source_code=source_code,
        steps=steps,
        seed=seed,
        validate=validate,
        use_coverage_strategy=True,
        use_semantic_strategy=True,
        coverage_data=coverage_data,
        priority_dependencies=priority_dependencies
    )


def analyze_code_complexity(source_code: str) -> Dict[str, int]:
    """Analyze code complexity to guide mutation strategies."""
    try:
        tree = ast.parse(source_code)
        
        stats = {
            'statements': 0,
            'functions': 0,
            'classes': 0,
            'variables': 0,
            'operators': 0,
            'loops': 0,
            'conditionals': 0
        }
        
        variables = set()
        
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AugAssign, ast.Expr)):
                stats['statements'] += 1
            elif isinstance(node, ast.FunctionDef):
                stats['functions'] += 1
            elif isinstance(node, ast.ClassDef):
                stats['classes'] += 1
            elif isinstance(node, ast.Name):
                variables.add(node.id)
            elif isinstance(node, (ast.BinOp, ast.Compare, ast.BoolOp)):
                stats['operators'] += 1
            elif isinstance(node, (ast.For, ast.While)):
                stats['loops'] += 1
            elif isinstance(node, ast.If):
                stats['conditionals'] += 1
        
        stats['variables'] = len(variables)
        
        return stats
        
    except SyntaxError:
        return {}


if __name__ == "__main__":
    # Simple test example
    test_code = '''
def calculate(x, y):
    result = x + y * 2
    if result > 10:
        result = result - 1
    return result

def main():
    a = 5
    b = 3
    print(calculate(a, b))
'''
    
    print("Original code:")
    print(test_code)
    print("\n" + "="*50 + "\n")
    
    # Perform mutation
    mutated_code, mutations = mutate_code(test_code, steps=3, seed=42)
    
    print("Mutated code:")
    print(mutated_code)
    print("\n" + "="*30 + "\n")
    
    print("Mutation records:")
    for mutation in mutations:
        print(f"Step {mutation['step'] + 1}: {mutation['operator']} - {mutation['node']}")

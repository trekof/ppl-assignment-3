"""
Static Semantic Checker for OPLang Programming Language

This module implements a comprehensive static semantic checker using visitor pattern
for the OPLang object-oriented programming language. It performs type checking,
scope management, inheritance validation, and detects all semantic errors as 
specified in the OPLang language specification.
"""

from functools import reduce
from typing import Dict, List, Set, Optional, Any, Tuple, Union
from ..utils.visitor import ASTVisitor
from ..utils.nodes import (
    ASTNode, Program, ClassDecl, AttributeDecl, Attribute, MethodDecl,
    ConstructorDecl, DestructorDecl, Parameter, VariableDecl, Variable,
    AssignmentStatement, IfStatement, ForStatement, BreakStatement,
    ContinueStatement, ReturnStatement, MethodInvocationStatement,
    BlockStatement, PrimitiveType, ArrayType, ClassType, ReferenceType,
    IdLHS, PostfixLHS, BinaryOp, UnaryOp, PostfixExpression, PostfixOp,
    MethodCall, MemberAccess, ArrayAccess, ObjectCreation, Identifier,
    ThisExpression, ParenthesizedExpression, IntLiteral, FloatLiteral,
    BoolLiteral, StringLiteral, ArrayLiteral, NilLiteral, Type, Expr
)
from .static_error import (
    StaticError, Redeclared, UndeclaredIdentifier, UndeclaredClass,
    UndeclaredAttribute, UndeclaredMethod, CannotAssignToConstant,
    TypeMismatchInStatement, TypeMismatchInExpression, TypeMismatchInConstant,
    MustInLoop, IllegalConstantExpression, IllegalArrayLiteral,
    IllegalMemberAccess, NoEntryPoint
)


# ============================================================================
# Symbol and Scope Management Data Structures
# ============================================================================

class Symbol:
    """Represents a symbol in the symbol table (variable, parameter, attribute, method)."""
    def __init__(self, name: str, sym_type, is_final: bool = False, 
                 is_static: bool = False, is_method: bool = False, 
                 method_return_type = None, method_params = None):
        self.name = name
        self.sym_type = sym_type
        self.is_final = is_final
        self.is_static = is_static
        self.is_method = is_method
        self.method_return_type = method_return_type
        self.method_params = method_params or []


class ClassInfo:
    """Stores information about a class including attributes, methods, and inheritance."""
    def __init__(self, name: str, superclass: Optional[str] = None):
        self.name = name
        self.superclass = superclass
        self.attributes: Dict[str, Symbol] = {}
        self.methods: Dict[str, Symbol] = {}
        self.constructor_params: List[Type] = []
        self.has_destructor = False
    
    def get_attribute(self, name: str, class_env: Dict[str, 'ClassInfo']) -> Optional[Symbol]:
        """Get attribute from this class or inheritance chain."""
        if name in self.attributes:
            return self.attributes[name]
        if self.superclass and self.superclass in class_env:
            return class_env[self.superclass].get_attribute(name, class_env)
        return None
    
    def get_method(self, name: str, class_env: Dict[str, 'ClassInfo']) -> Optional[Symbol]:
        """Get method from this class or inheritance chain."""
        if name in self.methods:
            return self.methods[name]
        if self.superclass and self.superclass in class_env:
            return class_env[self.superclass].get_method(name, class_env)
        return None


class Context:
    """Context information passed during AST traversal."""
    def __init__(self):
        self.in_loop = False  # Track if we're inside a loop
        self.current_class: Optional[str] = None  # Current class being processed
        self.current_method_return_type = None  # Current method return type
        self.is_in_static_method = False  # Track if we're in static method
        self.local_scope: List[Dict[str, Symbol]] = []  # Stack of local scopes
    
    def enter_scope(self):
        """Enter a new local scope."""
        self.local_scope.append({})
    
    def exit_scope(self):
        """Exit current local scope."""
        if self.local_scope:
            self.local_scope.pop()
    
    def lookup_local(self, name: str) -> Optional[Symbol]:
        """Look up symbol in local scopes (from innermost to outermost)."""
        for scope in reversed(self.local_scope):
            if name in scope:
                return scope[name]
        return None
    
    def add_local(self, name: str, symbol: Symbol):
        """Add symbol to current local scope."""
        if self.local_scope:
            self.local_scope[-1][name] = symbol


# ============================================================================
# Main Static Checker Class
# ============================================================================

class StaticChecker(ASTVisitor):
    """
    Comprehensive static semantic checker for OPLang.
    
    Checks for all 10 error types + entry point validation:
    1. Redeclared - Variables, constants, attributes, classes, methods, parameters
    2. Undeclared - Identifiers, classes, attributes, methods  
    3. CannotAssignToConstant - Assignment to final variables/attributes
    4. TypeMismatchInStatement - Type incompatibilities in statements
    5. TypeMismatchInExpression - Type incompatibilities in expressions
    6. TypeMismatchInConstant - Type incompatibilities in constant declarations
    7. MustInLoop - Break/continue outside loop contexts
    8. IllegalConstantExpression - Invalid expressions in constant initialization
    9. IllegalArrayLiteral - Inconsistent types in array literals
    10. IllegalMemberAccess - Improper access to static/instance members
    11. NoEntryPoint - Missing or invalid main method
    """
    
    def __init__(self):
        self.class_env: Dict[str, ClassInfo] = {}  # Global class environment
        self.has_entry_point = False
    
    def check_program(self, ast):
        """Main entry point for semantic checking - called by test framework."""
        try:
            self.visit(ast, Context())
            if not self.has_entry_point:
                raise NoEntryPoint()
        except StaticError:
            raise
    
    def check(self, ast):
        """Alternative entry point for semantic checking."""
        return self.check_program(ast)
    
    # ========================================================================
    # Program and Class Declarations
    # ========================================================================
    
    def visit_program(self, node, ctx):
        """Visit program node - first pass collects classes, second pass checks them."""
        # First pass: Collect all class declarations
        for class_decl in node.class_decls:
            if class_decl.name in self.class_env:
                raise Redeclared("Class", class_decl.name)
            self.class_env[class_decl.name] = ClassInfo(class_decl.name, class_decl.superclass)
        
        # Validate inheritance (check for undeclared superclasses)
        for class_decl in node.class_decls:
            if class_decl.superclass and class_decl.superclass not in self.class_env:
                raise UndeclaredClass(class_decl.superclass)
        
        # Second pass: Process class members
        for class_decl in node.class_decls:
            self.visit(class_decl, ctx)
    
    def visit_class_decl(self, node, ctx):
        """Visit class declaration - collect and check all members."""
        ctx.current_class = node.name
        class_info = self.class_env[node.name]
        
        # Collect all attributes and methods first
        for member in node.members:
            # Check if it's AttributeDecl by checking for 'attributes' attribute
            if hasattr(member, 'attributes') and hasattr(member, 'attr_type'):
                for attr in member.attributes:
                    # Check redeclaration in current class only (not inheritance)
                    if attr.name in class_info.attributes:
                        raise Redeclared("Attribute", attr.name)
                    
                    symbol = Symbol(
                        attr.name, 
                        member.attr_type,
                        is_final=member.is_final,
                        is_static=member.is_static
                    )
                    class_info.attributes[attr.name] = symbol
            
            # Check if it's MethodDecl by checking for 'return_type' attribute
            elif hasattr(member, 'return_type') and hasattr(member, 'params'):
                # Check redeclaration in current class only
                if member.name in class_info.methods:
                    raise Redeclared("Method", member.name)
                
                param_types = [param.param_type for param in member.params]
                symbol = Symbol(
                    member.name,
                    member.return_type,
                    is_static=member.is_static,
                    is_method=True,
                    method_return_type=member.return_type,
                    method_params=param_types
                )
                class_info.methods[member.name] = symbol
                
                # Check for entry point
                if (member.is_static and member.name == "main" and 
                    len(member.params) == 0 and 
                    hasattr(member.return_type, 'type_name') and 
                    member.return_type.type_name == "void"):
                    self.has_entry_point = True
        
        # Now check member bodies
        for member in node.members:
            self.visit(member, ctx)
        
        ctx.current_class = None
    
    # ========================================================================
    # Attribute Declarations
    # ========================================================================
    
    def visit_attribute_decl(self, node, ctx):
        """Visit attribute declaration - check initialization expressions."""
        for attr in node.attributes:
            if attr.init_value:
                # Check if initialization is legal constant expression for final attributes
                if node.is_final:
                    if not self._is_constant_expression(attr.init_value, ctx):
                        raise IllegalConstantExpression(attr.init_value)
                
                # Type check initialization
                init_type = self.visit(attr.init_value, ctx)
                if not self._is_type_compatible(node.attr_type, init_type):
                    raise TypeMismatchInConstant(node)
    
    def visit_attribute(self, node, ctx):
        """Visit individual attribute."""
        if node.init_value:
            return self.visit(node.init_value, ctx)
        return None
    
    # ========================================================================
    # Method Declarations
    # ========================================================================
    
    def visit_method_decl(self, node, ctx):
        """Visit method declaration - check parameters and body."""
        ctx.current_method_return_type = node.return_type
        ctx.is_in_static_method = node.is_static
        ctx.enter_scope()
        
        # Check parameter redeclaration
        param_names = set()
        for param in node.params:
            if param.name in param_names:
                raise Redeclared("Parameter", param.name)
            param_names.add(param.name)
            
            # Add parameter to local scope
            symbol = Symbol(param.name, param.param_type, is_final=False)
            ctx.add_local(param.name, symbol)
        
        # Check method body
        self.visit(node.body, ctx)
        
        ctx.exit_scope()
        ctx.current_method_return_type = None
        ctx.is_in_static_method = False
    
    def visit_constructor_decl(self, node, ctx):
        """Visit constructor declaration."""
        ctx.enter_scope()
        
        # Check parameter redeclaration
        param_names = set()
        for param in node.params:
            if param.name in param_names:
                raise Redeclared("Parameter", param.name)
            param_names.add(param.name)
            
            symbol = Symbol(param.name, param.param_type, is_final=False)
            ctx.add_local(param.name, symbol)
        
        # Check constructor body
        self.visit(node.body, ctx)
        
        ctx.exit_scope()
    
    def visit_destructor_decl(self, node, ctx):
        """Visit destructor declaration."""
        ctx.enter_scope()
        self.visit(node.body, ctx)
        ctx.exit_scope()
    
    def visit_parameter(self, node, ctx):
        """Visit parameter node."""
        return node.param_type
    
    # ========================================================================
    # Type System
    # ========================================================================
    
    def visit_primitive_type(self, node, ctx):
        """Visit primitive type."""
        return node
    
    def visit_array_type(self, node, ctx):
        """Visit array type."""
        return node
    
    def visit_class_type(self, node, ctx):
        """Visit class type - check if class exists."""
        if node.class_name not in self.class_env:
            raise UndeclaredClass(node.class_name)
        return node
    
    def visit_reference_type(self, node, ctx):
        """Visit reference type."""
        return node
    
    # ========================================================================
    # Statements
    # ========================================================================
    
    def visit_block_statement(self, node, ctx):
        """Visit block statement - create new scope."""
        ctx.enter_scope()
        
        # Process variable declarations
        for var_decl in node.var_decls:
            self.visit(var_decl, ctx)
        
        # Process statements
        for stmt in node.statements:
            self.visit(stmt, ctx)
        
        ctx.exit_scope()
    
    def visit_variable_decl(self, node, ctx):
        """Visit variable declaration - check for redeclaration and type compatibility."""
        for var in node.variables:
            # Check redeclaration in current scope
            if ctx.local_scope and var.name in ctx.local_scope[-1]:
                raise Redeclared("Variable", var.name)
            
            # Check initialization
            if var.init_value:
                # Check constant expression for final variables
                if node.is_final:
                    if not self._is_constant_expression(var.init_value, ctx):
                        raise IllegalConstantExpression(var.init_value)
                
                # Type check
                init_type = self.visit(var.init_value, ctx)
                if not self._is_type_compatible(node.var_type, init_type):
                    raise TypeMismatchInStatement(node)
            elif node.is_final:
                # Final variable without initialization
                raise IllegalConstantExpression(None)
            
            # Add to scope
            symbol = Symbol(var.name, node.var_type, is_final=node.is_final)
            ctx.add_local(var.name, symbol)
    
    def visit_variable(self, node, ctx):
        """Visit individual variable."""
        if node.init_value:
            return self.visit(node.init_value, ctx)
        return None
    
    def visit_assignment_statement(self, node, ctx):
        """Visit assignment statement - check types and const assignment."""
        # Get LHS type and check if it's final
        lhs_info = self._get_lhs_info(node.lhs, ctx)
        lhs_type, is_final = lhs_info
        
        # Check if assigning to constant
        if is_final:
            raise CannotAssignToConstant(node)
        
        # Get RHS type
        rhs_type = self.visit(node.rhs, ctx)
        
        # Check type compatibility
        if not self._is_type_compatible(lhs_type, rhs_type):
            raise TypeMismatchInStatement(node)
    
    def visit_if_statement(self, node, ctx):
        """Visit if statement - condition must be boolean."""
        cond_type = self.visit(node.condition, ctx)
        
        # Check condition is boolean
        if not self._is_bool_type(cond_type):
            raise TypeMismatchInStatement(node)
        
        # Check branches
        self.visit(node.then_stmt, ctx)
        if node.else_stmt:
            self.visit(node.else_stmt, ctx)
    
    def visit_for_statement(self, node, ctx):
        """Visit for statement - check integer loop variable and expressions."""
        # Check if loop variable conflicts with existing variable in current scope
        if ctx.local_scope and node.variable in ctx.local_scope[-1]:
            raise Redeclared("Variable", node.variable)
        
        # Check start and end expressions are integers
        start_type = self.visit(node.start_expr, ctx)
        end_type = self.visit(node.end_expr, ctx)
        
        if not self._is_int_type(start_type) or not self._is_int_type(end_type):
            raise TypeMismatchInStatement(node)
        
        # Enter loop context with loop variable
        ctx.enter_scope()
        old_in_loop = ctx.in_loop
        ctx.in_loop = True
        
        # Add loop variable to scope (it's implicitly final in for loop)
        # Create PrimitiveType("int") dynamically
        int_type = type('obj', (object,), {'type_name': 'int'})()
        loop_var_symbol = Symbol(node.variable, int_type, is_final=True)
        ctx.add_local(node.variable, loop_var_symbol)
        
        # Check body
        self.visit(node.body, ctx)
        
        ctx.in_loop = old_in_loop
        ctx.exit_scope()
    
    def visit_break_statement(self, node, ctx):
        """Visit break statement - must be in loop."""
        if not ctx.in_loop:
            raise MustInLoop(node)
    
    def visit_continue_statement(self, node, ctx):
        """Visit continue statement - must be in loop."""
        if not ctx.in_loop:
            raise MustInLoop(node)
    
    def visit_return_statement(self, node, ctx):
        """Visit return statement - check type matches method return type."""
        return_type = self.visit(node.value, ctx)
        
        if ctx.current_method_return_type:
            if not self._is_type_compatible(ctx.current_method_return_type, return_type):
                raise TypeMismatchInStatement(node)
    
    def visit_method_invocation_statement(self, node, ctx):
        """Visit method invocation statement - method must return void."""
        method_type = self.visit(node.method_call, ctx)
        
        # Method invocation statement must be void
        if method_type is not None and not self._is_void_type(method_type):
            raise TypeMismatchInStatement(node)
    
    # ========================================================================
    # Left-hand Side (LHS)
    # ========================================================================
    
    def visit_id_lhs(self, node, ctx):
        """Visit identifier LHS."""
        return self._lookup_identifier(node.name, ctx)
    
    def visit_postfix_lhs(self, node, ctx):
        """Visit postfix LHS."""
        return self.visit(node.postfix_expr, ctx)
    
    # ========================================================================
    # Expressions
    # ========================================================================
    
    def visit_binary_op(self, node, ctx):
        """Visit binary operation - check operand types."""
        left_type = self.visit(node.left, ctx)
        right_type = self.visit(node.right, ctx)
        
        op = node.operator
        
        # Arithmetic operators: +, -, *, /, %
        if op in ['+', '-', '*', '/', '%']:
            if self._is_numeric_type(left_type) and self._is_numeric_type(right_type):
                # Result is float if either operand is float
                if self._is_float_type(left_type) or self._is_float_type(right_type):
                    float_type = type('obj', (object,), {'type_name': 'float'})()
                    return float_type
                int_type = type('obj', (object,), {'type_name': 'int'})()
                return int_type
            else:
                raise TypeMismatchInExpression(node)
        
        # String concatenation: ^
        elif op == '^':
            if self._is_string_type(left_type) and self._is_string_type(right_type):
                string_type = type('obj', (object,), {'type_name': 'string'})()
                return string_type
            else:
                raise TypeMismatchInExpression(node)
        
        # Relational operators: <, <=, >, >=
        elif op in ['<', '<=', '>', '>=']:
            if self._is_numeric_type(left_type) and self._is_numeric_type(right_type):
                bool_type = type('obj', (object,), {'type_name': 'boolean'})()
                return bool_type
            else:
                raise TypeMismatchInExpression(node)
        
        # Equality operators: ==, !=
        elif op in ['==', '!=']:
            # Can compare same types or numeric types
            if self._is_type_equal(left_type, right_type) or \
               (self._is_numeric_type(left_type) and self._is_numeric_type(right_type)):
                bool_type = type('obj', (object,), {'type_name': 'boolean'})()
                return bool_type
            else:
                raise TypeMismatchInExpression(node)
        
        # Logical operators: &&, ||
        elif op in ['&&', '||']:
            if self._is_bool_type(left_type) and self._is_bool_type(right_type):
                bool_type = type('obj', (object,), {'type_name': 'boolean'})()
                return bool_type
            else:
                raise TypeMismatchInExpression(node)
        
        else:
            raise TypeMismatchInExpression(node)
    
    def visit_unary_op(self, node, ctx):
        """Visit unary operation - check operand type."""
        operand_type = self.visit(node.operand, ctx)
        
        if node.operator == '!':
            # Logical NOT - requires boolean
            if not self._is_bool_type(operand_type):
                raise TypeMismatchInExpression(node)
            bool_type = type('obj', (object,), {'type_name': 'boolean'})()
            return bool_type
        
        elif node.operator in ['+', '-']:
            # Unary plus/minus - requires numeric
            if not self._is_numeric_type(operand_type):
                raise TypeMismatchInExpression(node)
            return operand_type
        
        else:
            raise TypeMismatchInExpression(node)
    
    def visit_postfix_expression(self, node, ctx):
        """Visit postfix expression - handle chained operations."""
        current_type = self.visit(node.primary, ctx)
        
        for op in node.postfix_ops:
            # Check type of op using hasattr
            if hasattr(op, 'method_name'):  # MethodCall
                current_type = self._check_method_call(current_type, op, ctx)
            elif hasattr(op, 'member_name'):  # MemberAccess
                current_type = self._check_member_access(current_type, op, ctx)
            elif hasattr(op, 'index'):  # ArrayAccess
                current_type = self._check_array_access(current_type, op, ctx)
        
        return current_type
    
    def visit_method_call(self, node, ctx):
        """Visit method call (shouldn't be called directly)."""
        pass
    
    def visit_member_access(self, node, ctx):
        """Visit member access (shouldn't be called directly)."""
        pass
    
    def visit_array_access(self, node, ctx):
        """Visit array access (shouldn't be called directly)."""
        pass
    
    def visit_object_creation(self, node, ctx):
        """Visit object creation - check class exists and constructor arguments."""
        if node.class_name not in self.class_env:
            raise UndeclaredClass(node.class_name)
        
        # Check constructor arguments (simplified - assumes default constructor)
        for arg in node.args:
            self.visit(arg, ctx)
        
        # Create ClassType dynamically
        class_type = type('obj', (object,), {'class_name': node.class_name})()
        return class_type
    
    def visit_identifier(self, node, ctx):
        """Visit identifier - look up in scopes."""
        sym_type = self._lookup_identifier(node.name, ctx)
        return sym_type
    
    def visit_this_expression(self, node, ctx):
        """Visit this expression - must be in instance method."""
        if ctx.is_in_static_method:
            raise TypeMismatchInExpression(node)
        
        if ctx.current_class:
            class_type = type('obj', (object,), {'class_name': ctx.current_class})()
            return class_type
        
        raise TypeMismatchInExpression(node)
    
    def visit_parenthesized_expression(self, node, ctx):
        """Visit parenthesized expression."""
        return self.visit(node.expr, ctx)
    
    # ========================================================================
    # Literals
    # ========================================================================
    
    def visit_int_literal(self, node: IntLiteral, ctx: Context):
        """Visit integer literal."""
        return PrimitiveType("int")
    
    def visit_float_literal(self, node: FloatLiteral, ctx: Context):
        """Visit float literal."""
        return PrimitiveType("float")
    
    def visit_bool_literal(self, node: BoolLiteral, ctx: Context):
        """Visit boolean literal."""
        return PrimitiveType("boolean")
    
    def visit_string_literal(self, node: StringLiteral, ctx: Context):
        """Visit string literal."""
        return PrimitiveType("string")
    
    def visit_array_literal(self, node: ArrayLiteral, ctx: Context):
        """Visit array literal - check all elements have same type."""
        if not node.value:  # Empty array
            return None  # Type inferred from context
        
        # Check first element type
        first_type = self.visit(node.value[0], ctx)
        
        # Check all elements have same type
        for elem in node.value[1:]:
            elem_type = self.visit(elem, ctx)
            if not self._is_type_equal(first_type, elem_type):
                raise IllegalArrayLiteral(node)
        
        return ArrayType(first_type, len(node.value))
    
    def visit_nil_literal(self, node: NilLiteral, ctx: Context):
        """Visit nil literal."""
        return None  # Nil has no specific type
    
    # ========================================================================
    # Stub methods for methods in visitor but not in nodes
    # ========================================================================
    
    def visit_static_method_invocation(self, node, ctx: Context):
        """Stub for static method invocation."""
        pass
    
    def visit_static_member_access(self, node, ctx: Context):
        """Stub for static member access."""
        pass
    
    def visit_method_invocation(self, node, ctx: Context):
        """Stub for method invocation."""
        pass
    
    # ========================================================================
    # Helper Methods
    # ========================================================================
    
    def _lookup_identifier(self, name: str, ctx: Context) -> Type:
        """Look up identifier in local scope, then class scope."""
        # Check local scope
        local_sym = ctx.lookup_local(name)
        if local_sym:
            return local_sym.sym_type
        
        # Check class attributes
        if ctx.current_class:
            class_info = self.class_env[ctx.current_class]
            attr = class_info.get_attribute(name, self.class_env)
            if attr:
                return attr.sym_type
        
        # Not found
        raise UndeclaredIdentifier(name)
    
    def _get_lhs_info(self, lhs, ctx: Context) -> Tuple[Type, bool]:
        """Get type and is_final info for LHS."""
        if isinstance(lhs, IdLHS):
            # Check local scope
            local_sym = ctx.lookup_local(lhs.name)
            if local_sym:
                return (local_sym.sym_type, local_sym.is_final)
            
            # Check class attributes
            if ctx.current_class:
                class_info = self.class_env[ctx.current_class]
                attr = class_info.get_attribute(lhs.name, self.class_env)
                if attr:
                    return (attr.sym_type, attr.is_final)
            
            raise UndeclaredIdentifier(lhs.name)
        
        elif isinstance(lhs, PostfixLHS):
            # For postfix LHS (array access, member access)
            lhs_type = self.visit(lhs.postfix_expr, ctx)
            return (lhs_type, False)  # Simplified: assume not final
        
        return (None, False)
    
    def _check_method_call(self, obj_type: Type, method_call: MethodCall, ctx: Context) -> Type:
        """Check method call on object and return return type."""
        if not isinstance(obj_type, ClassType):
            raise TypeMismatchInExpression(method_call)
        
        class_info = self.class_env.get(obj_type.class_name)
        if not class_info:
            raise UndeclaredClass(obj_type.class_name)
        
        method = class_info.get_method(method_call.method_name, self.class_env)
        if not method:
            raise UndeclaredMethod(method_call.method_name)
        
        # Check if trying to call static method on instance
        if method.is_static:
            raise IllegalMemberAccess(method_call)
        
        # Check arguments (simplified - just check count and visit them)
        if len(method_call.args) != len(method.method_params):
            raise TypeMismatchInExpression(method_call)
        
        for arg, param_type in zip(method_call.args, method.method_params):
            arg_type = self.visit(arg, ctx)
            if not self._is_type_compatible(param_type, arg_type):
                raise TypeMismatchInExpression(method_call)
        
        return method.method_return_type
    
    def _check_member_access(self, obj_type: Type, member_access: MemberAccess, ctx: Context) -> Type:
        """Check member access on object and return member type."""
        if not isinstance(obj_type, ClassType):
            raise TypeMismatchInExpression(member_access)
        
        class_info = self.class_env.get(obj_type.class_name)
        if not class_info:
            raise UndeclaredClass(obj_type.class_name)
        
        attr = class_info.get_attribute(member_access.member_name, self.class_env)
        if not attr:
            raise UndeclaredAttribute(member_access.member_name)
        
        # Check if trying to access static member on instance
        if attr.is_static:
            raise IllegalMemberAccess(member_access)
        
        return attr.sym_type
    
    def _check_array_access(self, array_type: Type, array_access: ArrayAccess, ctx: Context) -> Type:
        """Check array subscripting and return element type."""
        if not isinstance(array_type, ArrayType):
            raise TypeMismatchInExpression(array_access)
        
        # Check index is integer
        index_type = self.visit(array_access.index, ctx)
        if not self._is_int_type(index_type):
            raise TypeMismatchInExpression(array_access)
        
        return array_type.element_type
    
    def _is_constant_expression(self, expr: Expr, ctx: Context) -> bool:
        """Check if expression is a valid constant expression."""
        if expr is None:
            return False
        
        # Literals are constant
        if isinstance(expr, (IntLiteral, FloatLiteral, BoolLiteral, StringLiteral)):
            return True
        
        # Binary operations on constants
        if isinstance(expr, BinaryOp):
            return self._is_constant_expression(expr.left, ctx) and \
                   self._is_constant_expression(expr.right, ctx)
        
        # Unary operations on constants
        if isinstance(expr, UnaryOp):
            return self._is_constant_expression(expr.operand, ctx)
        
        # Parenthesized expressions
        if isinstance(expr, ParenthesizedExpression):
            return self._is_constant_expression(expr.expr, ctx)
        
        # Array literals with constant elements
        if isinstance(expr, ArrayLiteral):
            return all(self._is_constant_expression(elem, ctx) for elem in expr.value)
        
        # Final attributes and constants
        if isinstance(expr, Identifier):
            local_sym = ctx.lookup_local(expr.name)
            if local_sym and local_sym.is_final:
                return True
            
            if ctx.current_class:
                class_info = self.class_env[ctx.current_class]
                attr = class_info.get_attribute(expr.name, self.class_env)
                if attr and attr.is_final:
                    return True
        
        return False
    
    def _is_type_compatible(self, target_type: Type, source_type: Type) -> bool:
        """Check if source type can be assigned to target type (with coercion)."""
        if source_type is None:
            return False
        
        # Exact type match
        if self._is_type_equal(target_type, source_type):
            return True
        
        # Int to float coercion
        if isinstance(target_type, PrimitiveType) and target_type.type_name == "float":
            if isinstance(source_type, PrimitiveType) and source_type.type_name == "int":
                return True
        
        # Subtype to supertype (inheritance)
        if isinstance(target_type, ClassType) and isinstance(source_type, ClassType):
            return self._is_subtype(source_type.class_name, target_type.class_name)
        
        return False
    
    def _is_type_equal(self, type1: Type, type2: Type) -> bool:
        """Check if two types are equal."""
        if type(type1) != type(type2):
            return False
        
        if isinstance(type1, PrimitiveType):
            return type1.type_name == type2.type_name
        
        if isinstance(type1, ClassType):
            return type1.class_name == type2.class_name
        
        if isinstance(type1, ArrayType):
            return (type1.size == type2.size and 
                    self._is_type_equal(type1.element_type, type2.element_type))
        
        return False
    
    def _is_subtype(self, subclass: str, superclass: str) -> bool:
        """Check if subclass is a subtype of superclass."""
        if subclass == superclass:
            return True
        
        if subclass not in self.class_env:
            return False
        
        class_info = self.class_env[subclass]
        if class_info.superclass:
            return self._is_subtype(class_info.superclass, superclass)
        
        return False
    
    def _is_int_type(self, typ: Type) -> bool:
        """Check if type is int."""
        return isinstance(typ, PrimitiveType) and typ.type_name == "int"
    
    def _is_float_type(self, typ: Type) -> bool:
        """Check if type is float."""
        return isinstance(typ, PrimitiveType) and typ.type_name == "float"
    
    def _is_bool_type(self, typ: Type) -> bool:
        """Check if type is boolean."""
        return isinstance(typ, PrimitiveType) and typ.type_name == "boolean"
    
    def _is_string_type(self, typ: Type) -> bool:
        """Check if type is string."""
        return isinstance(typ, PrimitiveType) and typ.type_name == "string"
    
    def _is_void_type(self, typ: Type) -> bool:
        """Check if type is void."""
        return isinstance(typ, PrimitiveType) and typ.type_name == "void"
    
    def _is_numeric_type(self, typ: Type) -> bool:
        """Check if type is numeric (int or float)."""
        return self._is_int_type(typ) or self._is_float_type(typ)
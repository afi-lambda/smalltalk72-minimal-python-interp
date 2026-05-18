#!/usr/bin/env python3
"""
Smalltalk-72 interpreter with activation records.

The fundamental change from v1:
  - Source is tokenized into a flat list of ST72 *objects* (not strings).
    Parenthesised groups (a b c) become vector objects — "code vectors".
  - Every message send creates an Arec:
        SELF  = receiver
        MESS  = code vector of remaining tokens from caller's MESS[PC..]
        PC    = 0  (index into MESS.items)
        RETN  = caller arec (or None at top)
        GLOB  = outermost arec (global env)
        CLAS  = class whose method is running
  - Operators :, ?, @, ^ all operate on the *current* arec, affecting PC.
  - `:name`  — evalfetch:  eval MESS[PC++], bind to name
  - `:@name` — quotefetch: take MESS[PC++] unevaluated, bind to name
  - `:#name` — reffetch:   like quotefetch but return atom reference
  - `?tok`   — if MESS[PC] matches tok: PC++, return true; else return false
  - `^expr`  — return expr to RETN's caller, resuming RETN.MESS from RETN.PC
  - `@name`  — unevaluated fetch (quotefetch) then active-return

This makes methods like `to if`, `to for`, `to repeat` actually work.
"""

import sys, re
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Object model
# ---------------------------------------------------------------------------

CLASSES = {}   # name -> class dict
GLOBALS = {}   # name -> ST72 object

def make_class(name, super_cls=None):
    c = {'_name': name, '_methods': {}, '_super': super_cls}
    CLASSES[name] = c
    return c

class_class  = make_class('class')
number_class = make_class('number')
float_class  = make_class('float',  number_class)
string_class = make_class('string')
atom_class   = make_class('atom')
vector_class = make_class('vector')    # also used as code vector / block
false_class  = make_class('falseclass')
arec_class   = make_class('arec')

# Singletons
nil_obj   = {'_class': class_class, '_name': 'nil',   '_nil': True}
true_obj  = {'_class': class_class, '_name': 'true',  '_true': True}
false_obj = {'_class': false_class, '_name': 'false', '_false': True}
_PRINTED  = {'_class': class_class, '_name': '__printed__'}   # REPL sentinel

GLOBALS.update({'nil': nil_obj, 'true': true_obj, 'false': false_obj})

# Atom table
_ATOMS = {}
def intern(name):
    if name not in _ATOMS:
        _ATOMS[name] = {'_class': atom_class, '_name': name, '_binding': nil_obj}
    return _ATOMS[name]

# Constructors
def wrap_num(v):
    return {'_class': float_class if isinstance(v, float) else number_class, '_value': v}

def wrap_str(s):    return {'_class': string_class, '_value': s}
def wrap_vec(lst):  return {'_class': vector_class, '_items': list(lst)}

def is_nil(o):   return isinstance(o, dict) and '_nil'   in o
def is_false(o): return isinstance(o, dict) and '_false' in o
def py_bool(o):  return not (is_nil(o) or is_false(o))
def st_bool(b):  return true_obj if b else false_obj

def atom_name(o):
    """Return printname of an atom, or None."""
    if isinstance(o, dict) and o.get('_class') is atom_class:
        return o['_name']
    return None


# ---------------------------------------------------------------------------
# Activation Record
# ---------------------------------------------------------------------------

class Arec:
    """
    A live activation record.
    MESS  : list of ST72 objects (the message stream)
    PC    : int, index into MESS (0-based)
    SELF  : ST72 object (receiver)
    RETN  : Arec | None  (caller's arec, to return to)
    GLOB  : Arec | None  (outermost / global arec)
    CLAS  : class dict | None
    locals: dict of name -> value for this activation
    """
    __slots__ = ('MESS', 'PC', 'SELF', 'RETN', 'GLOB', 'CLAS', 'locals')

    def __init__(self, mess, self_obj, retn, glob, clas):
        self.MESS   = mess
        self.PC     = 0
        self.SELF   = self_obj
        self.RETN   = retn
        self.GLOB   = glob
        self.CLAS   = clas
        self.locals = {}

    def peek(self):
        return self.MESS[self.PC] if self.PC < len(self.MESS) else nil_obj

    def fetch(self):
        if self.PC >= len(self.MESS):
            return nil_obj
        v = self.MESS[self.PC]; self.PC += 1
        return v

    def lookup(self, name):
        if name in self.locals:
            return self.locals[name]
        if name in GLOBALS:
            return GLOBALS[name]
        return None

    def bind(self, name, val):
        self.locals[name] = val

    def __repr__(self):
        cn = self.CLAS['_name'] if self.CLAS else 'top'
        return f'<Arec {cn} PC={self.PC}/{len(self.MESS)}>'


# ---------------------------------------------------------------------------
# Tokeniser -> ST72 objects
# ---------------------------------------------------------------------------

_TOK_RE = re.compile(r"""
    '(?:[^']|'')*'           |   # single-quoted string
    \d+\.\d+                 |   # float
    0[0-7]+                  |   # octal integer
    \d+                      |   # decimal integer
    [a-zA-Z_][a-zA-Z0-9_]*  |   # identifier / keyword
    <-                       |   # assign arrow
    =>                       |   # conditional arrow
    <=                       |   # less-or-equal
    >=                       |   # greater-or-equal
    ~=                       |   # not-equal
    ::                       |   # double colon
    ~~                       |   # double-tilde (negate)
    [()<>\[\].,;:@#\^?=!~&|+\-*/$`{}]
""", re.VERBOSE)

def _tok_to_obj(tok):
    if tok.startswith("'"):
        return wrap_str(tok[1:-1].replace("''", "'"))
    if re.match(r'^\d+\.\d+$', tok):
        return wrap_num(float(tok))
    if re.match(r'^0[0-7]+$', tok) and len(tok) > 1:
        return wrap_num(int(tok, 8))
    if re.match(r'^\d+$', tok):
        return wrap_num(int(tok))
    return intern(tok)

def tokenise(src):
    """Tokenise source into a flat list of ST72 objects.
    Parenthesised groups become vector (code vector) objects."""
    raw = _TOK_RE.findall(src)
    objs, _ = _build(raw, 0, top=True)
    return objs

def _build(raw, pos, top=False):
    result = []
    while pos < len(raw):
        tok = raw[pos]
        if tok == '(':
            pos += 1
            inner, pos = _build(raw, pos, top=False)
            result.append(wrap_vec(inner))
        elif tok == ')':
            if not top: pos += 1
            break
        else:
            result.append(_tok_to_obj(tok))
            pos += 1
    return result, pos


# ---------------------------------------------------------------------------
# Control-flow signals
# ---------------------------------------------------------------------------

class ReturnSignal(Exception):
    def __init__(self, value): self.value = value

class DoneSignal(Exception):
    def __init__(self, value=None): self.value = value if value is not None else nil_obj

class AgainSignal(Exception):
    pass


# ---------------------------------------------------------------------------
# Interpreter
# ---------------------------------------------------------------------------

class Interpreter:
    def __init__(self):
        self._install_primitives()
        install_kernel(self)

    def emit(self, s):
        sys.stdout.write(s); sys.stdout.flush()

    # ------------------------------------------------------------------ run

    def run(self, src):
        objs = tokenise(src)
        arec = Arec(objs, nil_obj, None, None, None)
        return self.eval_arec(arec)

    # ---------------------------------------------------- eval_arec (main loop)

    def eval_arec(self, arec):
        """Evaluate all statements in arec.MESS, separated by '.' atoms."""
        result = nil_obj
        while arec.PC < len(arec.MESS):
            obj = arec.peek()
            if atom_name(obj) == '.':
                arec.fetch(); continue
            result = self.eval_stmt(arec)
        return result

    # -------------------------------------------------- eval_stmt (one expression)

    def eval_stmt(self, arec):
        """
        Evaluate one expression from arec.MESS.
        Handles prefix operators, then flows into eval_messages for chaining.
        """
        obj = arec.peek()
        if is_nil(obj): return nil_obj
        name = atom_name(obj)

        # ^ is truly terminal (raises ReturnSignal)
        if name == '^':
            arec.fetch()
            val = self.eval_expr(arec)
            raise ReturnSignal(val)

        # to is a definition form, not an expression
        if name == 'to':
            arec.fetch()
            return self._handle_to(arec)

        # All other prefix operators yield a value that may have messages after it
        if name == '@':
            arec.fetch()
            result = self._handle_at(arec)
            return self.eval_messages(result, arec)

        if name == ':':
            arec.fetch()
            result = self._colon_fetch(arec)
            return self.eval_messages(result, arec)

        if name == '?':
            arec.fetch()
            result = self._quest_match(arec)   # returns true_obj or false_obj
            return self.eval_messages(result, arec)   # picks up => that follows

        if name == '#':
            arec.fetch()
            nxt = arec.fetch()
            return self.eval_messages(nxt, arec)

        if name == '~~':
            arec.fetch()
            val = self.eval_primary(arec)
            if isinstance(val, dict) and '_value' in val:
                result = wrap_num(-val['_value'])
            else:
                result = nil_obj
            return self.eval_messages(result, arec)

        # Normal expression
        return self.eval_expr(arec)

    # ------------------------------------------------ eval_expr (primary + messages)

    def eval_expr(self, arec):
        """Evaluate primary then consume any messages."""
        primary = self.eval_primary(arec)
        return self.eval_messages(primary, arec)

    def eval_primary(self, arec):
        """Evaluate one primary value from arec.MESS."""
        obj = arec.fetch()
        if is_nil(obj): return nil_obj
        cls = obj.get('_class') if isinstance(obj, dict) else None

        # Self-evaluating: numbers, strings
        if cls in (number_class, float_class, string_class):
            return obj

        # Code vector (parenthesised group) — execute it inline
        if cls is vector_class:
            return self.eval_codevec(obj, arec)

        # Atom — handle prefix operators that can appear as primaries
        if cls is atom_class:
            name = atom_name(obj)
            if name == '~~':
                val = self.eval_primary(arec)
                if isinstance(val, dict) and '_value' in val:
                    return wrap_num(-val['_value'])
                return nil_obj
            if name == '^':
                val = self.eval_expr(arec)
                raise ReturnSignal(val)
            if name == '@':
                return self._handle_at(arec)
            if name == ':':
                return self._colon_fetch(arec)
            if name == '?':
                return self._quest_match(arec)
            return self.lookup_atom(obj, arec)

        return nil_obj

    def lookup_atom(self, atom_obj, arec):
        name = atom_obj['_name']
        # Pseudo-variables
        if name == 'SELF':  return arec.SELF
        if name == 'nil':   return nil_obj
        if name == 'true':  return true_obj
        if name == 'false': return false_obj

        # Local variables: return value as-is (never auto-call)
        if name in arec.locals:
            found = arec.locals[name]
            if callable(found): return found([], arec)
            return found

        # Globals: code vectors are auto-called (they are named functions)
        if name in GLOBALS:
            found = GLOBALS[name]
            if isinstance(found, dict) and found.get('_class') is vector_class:
                if found.get('_is_fn'):   # only auto-call named functions
                    return self._call_method(atom_obj, found, arec)
                return found   # data vector — return as value
            if callable(found):
                return found([], arec)
            return found

        # Class lookup
        if name in CLASSES:
            return CLASSES[name]
        # Return the atom itself (unbound)
        return atom_obj

    # ------------------------------------------------ eval_mul / eval_add (precedence helpers)

    def eval_mul(self, arec):
        """Parse a multiplicative expression (* / mod) for use as RHS of + -."""
        result = self.eval_primary(arec)
        while arec.PC < len(arec.MESS):
            name = atom_name(arec.peek())
            if name not in ('*', '/', 'mod'):
                break
            arec.fetch()
            arg = self.eval_primary(arec)
            result = self._dispatch(result, name, arg, arec)
        return result

    def eval_add(self, arec):
        """Parse an additive expression (+ -) for use as RHS of relational ops."""
        result = self.eval_mul(arec)
        while arec.PC < len(arec.MESS):
            name = atom_name(arec.peek())
            if name not in ('+', '-'):
                break
            arec.fetch()
            arg = self.eval_mul(arec)
            result = self._dispatch(result, name, arg, arec)
        return result

    # ------------------------------------------------ eval_messages

    def eval_messages(self, receiver, arec):
        """
        Consume message sends from arec.MESS and apply to receiver.
        Stops at '.', end-of-stream, or tokens that don't form a message.
        """
        result = receiver
        while arec.PC < len(arec.MESS):
            nxt = arec.peek()
            name = atom_name(nxt)

            if name is None or name in ('.', ')'):
                break

            # <- assignment
            if name == '<-':
                arec.fetch()
                val = self.eval_expr(arec)
                result = self._do_assign(result, val, arec)
                break  # assignment ends chain

            # => conditional
            elif name == '=>':
                arec.fetch()
                if py_bool(result):
                    # Consequent is next item; if it's a code vec, run it
                    cons_obj = arec.fetch()
                    cons_val = self.eval_value_item(cons_obj, arec)
                    result = cons_val
                else:
                    arec.fetch()   # skip consequent
                    result = nil_obj

            # Multiplicative (high precedence): * / mod
            elif name in ('*', '/', 'mod'):
                arec.fetch()
                arg = self.eval_primary(arec)
                result = self._dispatch(result, name, arg, arec)

            # Additive: + -
            elif name in ('+', '-'):
                arec.fetch()
                arg = self.eval_mul(arec)   # parse higher-prec RHS
                result = self._dispatch(result, name, arg, arec)

            # Relational / boolean: = < > <= >= ~= and or
            elif name in ('=', '<', '>', '<=', '>=', '~=', 'and', 'or'):
                arec.fetch()
                arg = self.eval_add(arec)   # parse additive RHS
                result = self._dispatch(result, name, arg, arec)

            # Unary identifier message
            elif re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name or ''):
                # Don't consume keywords that start new statements
                if name in ('to', 'done', 'again'):
                    break
                arec.fetch()
                result = self._dispatch(result, name, nil_obj, arec)

            # ~~ prefix as continuation (unusual but handle it)
            elif name == '~~':
                arec.fetch()
                if isinstance(result, dict) and '_value' in result:
                    result = wrap_num(-result['_value'])

            else:
                break

        return result

    def eval_value_item(self, obj, arec):
        """Evaluate a single object that was fetched — if code vec, run it."""
        if not isinstance(obj, dict): return nil_obj
        cls = obj.get('_class')
        if cls is vector_class:
            return self.eval_codevec(obj, arec)
        if cls in (number_class, float_class, string_class):
            return obj
        if cls is atom_class:
            return self.lookup_atom(obj, arec)
        return obj

    # ------------------------------------------------ eval_codevec

    def eval_codevec(self, vec, parent_arec):
        """
        Execute a code vector as a sequence of statements.
        Creates an inner arec that shares parent's SELF and locals.
        RETN is inherited from parent so nested : and ? still address
        the original call-site (the arec that called the enclosing 'to').
        """
        inner = Arec(
            mess    = vec['_items'],
            self_obj = parent_arec.SELF,
            retn    = parent_arec.RETN,   # inherit RETN, not parent itself
            glob    = parent_arec,
            clas    = parent_arec.CLAS,
        )
        inner.locals = dict(parent_arec.locals)
        result = self.eval_arec(inner)
        # Write-back mutated locals to parent
        parent_arec.locals.update(inner.locals)
        return result

    # ------------------------------------------------ @ handler

    def _handle_at(self, arec):
        """Handle @name, @name <- val, or @(vec) (unevaluated vector literal)."""
        nxt = arec.peek()
        nxt_name = atom_name(nxt)

        # @(items) — return the code vector unevaluated (vector literal)
        if isinstance(nxt, dict) and nxt.get('_class') is vector_class:
            arec.fetch()
            return nxt

        if nxt_name:
            arec.fetch()
            # @name <- val  is a global assignment
            if atom_name(arec.peek()) == '<-':
                arec.fetch()
                val = self.eval_expr(arec)
                GLOBALS[nxt_name] = val
                intern(nxt_name)['_binding'] = val
                return val
            # @name as value — return the global (unevaluated)
            found = arec.lookup(nxt_name)
            return found if found is not None else intern(nxt_name)
        return nil_obj

    # ------------------------------------------------ : (colon) evalfetch

    def _colon_fetch(self, arec):
        """
        : [@ | #] [name]
        Fetches and (optionally) evaluates the next item from the CALLER's MESS.
        Binds result to 'name' in the current arec.
        """
        caller = arec.RETN if arec.RETN else arec

        # Check modifier: :@ (quoted) or :# (ref)
        nxt = arec.peek()
        nxt_name = atom_name(nxt)
        quoted = False

        if nxt_name == '@':
            arec.fetch(); quoted = True
            nxt = arec.peek(); nxt_name = atom_name(nxt)
        elif nxt_name == '#':
            arec.fetch(); quoted = True   # ref is also unevaluated
            nxt = arec.peek(); nxt_name = atom_name(nxt)

        # Binding name (optional)
        bind_name = None
        if nxt_name and re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', nxt_name):
            arec.fetch()
            bind_name = nxt_name

        # Fetch from caller — evaluate one primary expression.
        # We use eval_primary (not eval_stmt) so we don't greedily consume
        # keyword tokens like 'then'/'else' that belong to the caller's
        # method dispatch, not to this argument.
        if quoted:
            raw = caller.fetch()
            val = raw
        else:
            val = self.eval_primary(caller)

        if bind_name:
            arec.bind(bind_name, val)
        return val

    # ------------------------------------------------ ? (quest) match

    def _quest_match(self, arec):
        """
        ?token — match next item in caller's MESS.
        If match: consume it, return true.
        Else: return false.
        """
        caller = arec.RETN if arec.RETN else arec

        # The token to match is next in this arec's MESS
        tok_obj = arec.fetch()
        tok_name = atom_name(tok_obj)
        if tok_name is None:
            return false_obj

        cand = caller.peek()
        cand_name = atom_name(cand)

        # Also handle matching against a vector (sub-expression)
        if tok_name == cand_name:
            caller.fetch()
            return true_obj
        return false_obj

    # ------------------------------------------------ assignment

    def _do_assign(self, target, value, arec):
        if isinstance(target, dict):
            # Check if the object has a '<-' method (e.g. disp, stream objects)
            cls = target.get('_class')
            c = cls
            while c is not None:
                m = c.get('_methods', {}).get('<-')
                if m is not None:
                    if callable(m): return m(target, value, arec)
                    break
                c = c.get('_super')
            # Atom assignment
            if cls is atom_class:
                name = target['_name']
                GLOBALS[name] = value
                target['_binding'] = value
                return value
        return value

    # ------------------------------------------------ dispatch

    def _dispatch(self, receiver, selector, arg, arec):
        """Look up and call a method."""
        if callable(receiver):
            return receiver([arg], arec)

        if not isinstance(receiver, dict):
            return nil_obj

        cls = receiver.get('_class')
        c = cls
        while c is not None:
            m = c.get('_methods', {}).get(selector)
            if m is not None:
                if callable(m):
                    return m(receiver, arg, arec)
                if isinstance(m, dict) and m.get('_class') is vector_class:
                    return self._call_method(receiver, m, arec)
                return m
            c = c.get('_super')
        return nil_obj

    def _call_method(self, receiver, method_vec, caller_arec):
        """
        Invoke a code-vector method.
        The method body runs in a new arec; its RETN is the caller,
        so : and ? can consume from caller_arec.MESS.
        """
        method_arec = Arec(
            mess    = method_vec['_items'],
            self_obj = receiver,
            retn    = caller_arec,
            glob    = caller_arec,
            clas    = receiver.get('_class'),
        )
        try:
            return self.eval_arec(method_arec)
        except ReturnSignal as r:
            return r.value

    # ------------------------------------------------ `to` definition

    def _handle_to(self, arec):
        """to name [params...] (body) — register a global function."""
        name_obj = arec.fetch()
        name = atom_name(name_obj)
        if not name:
            return nil_obj

        # Collect any param-name atoms until we hit a code vector
        body = None
        while arec.PC < len(arec.MESS):
            obj = arec.peek()
            if isinstance(obj, dict) and obj.get('_class') is vector_class:
                body = arec.fetch()
                break
            a = atom_name(obj)
            if a and a not in ('.', '(', ')'):
                arec.fetch()   # consume param name (we store body only for now)
            elif a == '.':
                break
            else:
                arec.fetch()

        if body is None:
            return nil_obj

        body['_is_fn'] = True
        GLOBALS[name] = body
        return intern(name)

    # ------------------------------------------------ show (pretty print)

    def show(self, obj):
        if obj is nil_obj:    return 'nil'
        if obj is true_obj:   return 'true'
        if obj is false_obj:  return 'false'
        if obj is _PRINTED:   return None
        if not isinstance(obj, dict):
            return repr(obj)
        cls = obj.get('_class')
        if cls in (number_class, float_class):
            v = obj['_value']
            return str(v)   # preserve float repr
        if cls is string_class:
            return "'" + obj['_value'].replace("'", "''") + "'"
        if cls is atom_class:
            return obj['_name']
        if cls is vector_class:
            inner = ' '.join(self.show(x) for x in obj.get('_items', []))
            return f'({inner})'
        n   = obj.get('_name', '')
        cn  = cls['_name'] if isinstance(cls, dict) else '?'
        return f'a {n or cn}'

    # ------------------------------------------------ primitives

    def _install_primitives(self):
        it = self

        # ---- numbers ----
        def num_op(op):
            def m(self_, arg, arec):
                v1 = self_['_value']
                v2 = arg['_value'] if isinstance(arg, dict) and '_value' in arg else 0
                try:
                    if op == '+':   return wrap_num(v1 + v2)
                    if op == '-':   return wrap_num(v1 - v2)
                    if op == '*':   return wrap_num(v1 * v2)
                    if op == '/':
                        if v2 == 0: return nil_obj
                        return wrap_num(v1 // v2 if type(v1) is int and type(v2) is int
                                        else v1 / v2)
                    if op == 'mod': return wrap_num(v1 % v2) if v2 else nil_obj
                    # Comparisons: require other to also be a number
                    has_v2 = isinstance(arg, dict) and '_value' in arg
                    if op == '=':   return st_bool(has_v2 and v1 == v2)
                    if op == '~=':  return st_bool(not has_v2 or v1 != v2)
                    if not has_v2:  return false_obj
                    if op == '<':   return st_bool(v1 <  v2)
                    if op == '>':   return st_bool(v1 >  v2)
                    if op == '<=':  return st_bool(v1 <= v2)
                    if op == '>=':  return st_bool(v1 >= v2)
                except Exception: pass
                return nil_obj
            return m

        def num_print(self_, arg, arec):
            v = self_['_value']
            it.emit(str(v))
            return _PRINTED

        def num_neg(self_, arg, arec): return wrap_num(-self_['_value'])

        for cls in (number_class, float_class):
            cls['_methods'].update({
                k: num_op(k) for k in
                ('+', '-', '*', '/', 'mod', '=', '<', '>', '<=', '>=', '~=')
            })
            cls['_methods'].update({'print': num_print, 'neg': num_neg,
                                    'printNl': num_print})

        # ---- strings ----
        def str_print(self_, arg, arec):
            it.emit(self_['_value']); return _PRINTED
        def str_println(self_, arg, arec):
            it.emit(self_['_value']); it.emit('\n'); return _PRINTED
        def str_len(self_, arg, arec): return wrap_num(len(self_['_value']))
        def str_add(self_, arg, arec):
            s2 = arg['_value'] if isinstance(arg, dict) and '_value' in arg else ''
            return wrap_str(self_['_value'] + s2)
        def str_eq(self_, arg, arec):
            s2 = arg['_value'] if isinstance(arg, dict) and '_value' in arg else None
            return st_bool(self_['_value'] == s2)
        def str_at(self_, arg, arec):
            # Fetch index from stream (at is a 1-argument method)
            idx = it.eval_primary(arec) if is_nil(arg) else arg
            i = idx['_value'] if isinstance(idx, dict) and '_value' in idx else 1
            s = self_['_value']
            return wrap_num(ord(s[i-1])) if 1 <= i <= len(s) else nil_obj

        string_class['_methods'].update({
            'print': str_print, 'printNl': str_println,
            'length': str_len, '+': str_add, '=': str_eq, 'at': str_at,
        })

        # ---- atoms ----
        def atom_print(self_, arg, arec):
            it.emit(self_['_name']); return _PRINTED
        def atom_eval(self_, arg, arec):
            return GLOBALS.get(self_['_name'], self_)
        def atom_chars(self_, arg, arec): return wrap_str(self_['_name'])
        def atom_assign(self_, arg, arec):
            name = self_['_name']
            GLOBALS[name] = arg; self_['_binding'] = arg; return arg

        atom_class['_methods'].update({
            'print': atom_print, 'eval': atom_eval,
            'chars': atom_chars, '<-': atom_assign,
        })

        # ---- vectors ----
        def vec_print(self_, arg, arec):
            it.emit(it.show(self_)); return _PRINTED
        def vec_len(self_, arg, arec): return wrap_num(len(self_.get('_items', [])))
        def vec_at(self_, arg, arec):
            # Fetch index from stream (at is a 1-argument method)
            idx = it.eval_primary(arec) if is_nil(arg) else arg
            i = idx['_value'] if isinstance(idx, dict) and '_value' in idx else 1
            items = self_.get('_items', [])
            return items[i-1] if 1 <= i <= len(items) else nil_obj
        def vec_eval(self_, arg, arec):
            return it.eval_codevec(self_, arec)

        vector_class['_methods'].update({
            'print': vec_print, 'length': vec_len, 'at': vec_at, 'eval': vec_eval,
        })

        # ---- false ----
        def false_or(self_, arg, arec):   return st_bool(py_bool(arg))
        def false_and(self_, arg, arec):  return false_obj
        def false_not(self_, arg, arec):  return true_obj
        def false_print(self_, arg, arec): it.emit('false'); return _PRINTED

        false_class['_methods'].update({
            'or': false_or, 'and': false_and, 'not': false_not, 'print': false_print,
        })

        # 'eval' on self-evaluating types returns self
        def self_eval(self_, arg, arec): return self_
        for cls in (number_class, float_class, string_class, atom_class,
                    false_class, class_class):
            cls['_methods'].setdefault('eval', self_eval)

        # ---- true / general ----
        def true_not(self_, arg, arec):   return false_obj
        def true_print(self_, arg, arec): it.emit('true'); return _PRINTED

        def true_and(self_, arg, arec): return st_bool(py_bool(arg))
        def true_or(self_, arg, arec):  return true_obj
        def identity_eq(self_, arg, arec): return st_bool(self_ is arg)
        def identity_ne(self_, arg, arec): return st_bool(self_ is not arg)
        class_class['_methods'].update({
            'print': true_print, 'not': true_not,
            'and': true_and, 'or': true_or,
            '=': identity_eq, '~=': identity_ne,
        })

        # ---- global callables ----
        def g_cr(args, arec):   it.emit('\n'); return _PRINTED
        def g_sp(args, arec):   it.emit(' ');  return _PRINTED
        def g_null(args, arec):
            # Fetch argument from arec's stream (like a : fetch)
            o = it.eval_primary(arec) if args == [] else args[0]
            return st_bool(is_nil(o))
        def g_eq(args, arec):
            a = it.eval_primary(arec) if args == [] else (args[0] if len(args)>0 else nil_obj)
            b = it.eval_primary(arec)
            return st_bool(a is b)
        def g_print(args, arec):
            o = it.eval_primary(arec) if args == [] else (args[0] if args else nil_obj)
            it.emit(it.show(o)); return _PRINTED
        def g_error(args, arec):
            msg = it.eval_primary(arec) if args == [] else (args[0] if args else nil_obj)
            raise RuntimeError(f'ST72 error: {it.show(msg)}')

        # repeat: takes next code-vector from caller's MESS and loops it
        def g_repeat(args, arec):
            caller = arec   # repeat itself is called as a global function
            # The body is the next item in the CALLING context's stream.
            # Since repeat is looked up and called via lookup_atom -> eval_messages,
            # 'arec' here is the arec that called repeat; the body is next in arec.MESS.
            # But we're called as a global callable, so we need the arec that
            # triggered the call — which is passed as the second arg.
            # Actually with our calling convention, 'arec' is the caller's arec.
            body_obj = arec.fetch()
            if not (isinstance(body_obj, dict) and
                    body_obj.get('_class') is vector_class):
                return nil_obj
            result = nil_obj
            while True:
                try:
                    result = it.eval_codevec(body_obj, arec)
                except DoneSignal as d:
                    return d.value
                except AgainSignal:
                    continue
            return result

        def g_done(args, arec):
            val = args[0] if args else nil_obj
            raise DoneSignal(val)

        def g_again(args, arec):
            raise AgainSignal()

        # ---- for loop ----
        # Syntax: for var [<- start] [to stop] [by step] do (body)
        # All keywords optional; defaults: start=1, stop=start, step=1
        def g_for(args, arec):
            # var name (unevaluated atom)
            var_obj = arec.fetch()
            var_name = atom_name(var_obj)
            if not var_name:
                return nil_obj

            # optional <- start (explicit)
            # If '<-' present: start is given. If 'to' present: stop is given.
            # ALLDEFS semantics: for i to N  means start=1, stop=N
            #                    for i <- M to N  means start=M, stop=N
            #                    for i N  (bare)  means start=1, stop=N
            has_start = False
            start = wrap_num(1)
            if atom_name(arec.peek()) == '<-':
                arec.fetch()
                start = it.eval_primary(arec)
                has_start = True

            # optional to stop  (or bare stop if no <- was seen)
            if atom_name(arec.peek()) == 'to':
                arec.fetch()
                stop = it.eval_primary(arec)
            elif not has_start:
                # bare: for i N do — N is the stop, start defaults to 1
                stop = it.eval_primary(arec)
            else:
                stop = start

            # optional by step
            step = wrap_num(1)
            if atom_name(arec.peek()) == 'by':
                arec.fetch()
                step = it.eval_primary(arec)

            # consume 'do' keyword if present
            if atom_name(arec.peek()) == 'do':
                arec.fetch()

            # body (code vector)
            body_obj = arec.fetch()
            if not (isinstance(body_obj, dict) and
                    body_obj.get('_class') is vector_class):
                return nil_obj

            sv = start['_value']
            ev = stop['_value']
            stv = step['_value']

            result = nil_obj
            i = sv
            while (stv > 0 and i <= ev) or (stv < 0 and i >= ev):
                # Bind loop variable as a local in the body's parent arec
                GLOBALS[var_name] = wrap_num(i)
                try:
                    result = it.eval_codevec(body_obj, arec)
                except DoneSignal as d:
                    return d.value
                except AgainSignal:
                    pass
                i += stv
            return result

        # ---- disp: output stream object (simplified: disp <- n prints chr(n)) ----
        disp_class = make_class('dispclass')
        disp_obj = {'_class': disp_class, '_name': 'disp'}

        def disp_assign(self_, arg, arec):
            if isinstance(arg, dict):
                if arg.get('_class') is string_class:
                    it.emit(arg['_value'])
                elif '_value' in arg:
                    v = arg['_value']
                    if isinstance(v, float): v = int(v)
                    it.emit(chr(v) if isinstance(v, int) and 0 <= v < 128 else '?')
            return _PRINTED
        def disp_print(self_, arg, arec): return _PRINTED

        disp_class['_methods']['<-'] = disp_assign
        disp_class['_methods']['print'] = disp_print
        disp_class['_methods']['clear'] = lambda s,a,ar: _PRINTED

        GLOBALS.update({
            'cr': g_cr, 'sp': g_sp, 'null': g_null,
            'eq': g_eq, 'print': g_print, 'error': g_error,
            'repeat': g_repeat, 'done': g_done, 'again': g_again,
            'for': g_for,
            'disp': disp_obj,
        })


# ---------------------------------------------------------------------------
# Kernel library  — installed at interpreter startup
# Faithful transcriptions of ALLDEFS definitions (minus CODE primitives)
# ---------------------------------------------------------------------------

KERNEL_DEFS = '''
to - x (: x. 0 - x)
to min a b (: a. : b. (a < b) => (^ a). ^ b)
to max a b (: a. : b. (a > b) => (^ a). ^ b)
to between lo hi x (: lo. : hi. : x. (x >= lo) and (x <= hi))
to if c (:c. ?then => (:@body. @alt <- false. ?else => (:@alt). c => (^ body eval). ^ alt eval))
to abs x (: x. (x < 0) => (^ 0 - x). ^ x)
to not x (: x. x => (^ false). true)
to and a b (: a. : b. a => (^ b eval). false)
to or  a b (: a. : b. a => (^ true). b eval)
to nprint n (: n. (n = 0) => (^ nil). nprint (n / 10). disp <- (48 + (n mod 10)))
to print x (: x. x print)
to cr2 (disp <- 13)
'''

def install_kernel(interp):
    """Install the kernel library into an interpreter."""
    interp.run(KERNEL_DEFS)


# ---------------------------------------------------------------------------
# ALLDEFS kernel loader
# ---------------------------------------------------------------------------

def load_kernel(interp, path):
    try:
        with open(path, encoding='latin-1', errors='replace') as f:
            text = f.read()
    except FileNotFoundError:
        print(f'(ALLDEFS not found at {path})')
        return

    skip = {'ev', 't', 'class', 'number', 'vector', 'atom', 'string',
            'float', 'falseclass', 'arec', 'leech', 'mem', 'mouse',
            'kbd', 'TTY', 'disp', 'stream', 'dispframe', 'fill',
            'read', 'print', 'substr', 'vecmod'}

    count = 0
    for m in re.finditer(r'\bto\s+(\w+)((?:\s+\w+)*)\s*(\([^)]*\))', text, re.DOTALL):
        name, body_src = m.group(1), m.group(3)
        if name in skip: continue
        if 'CODE' in body_src: continue
        try:
            objs = tokenise(body_src)
            if not objs: continue
            # body_src is already parenthesised so objs[0] is the code vector
            body = objs[0] if (len(objs) == 1 and
                               isinstance(objs[0], dict) and
                               objs[0].get('_class') is vector_class) \
                           else wrap_vec(objs)
            body['_is_fn'] = True
            GLOBALS[name] = body
            count += 1
        except Exception:
            pass
    print(f'(Loaded {count} kernel definitions from ALLDEFS)')


# ---------------------------------------------------------------------------
# REPL
# ---------------------------------------------------------------------------

BANNER = """\
╔═══════════════════════════════════════════════════════╗
║  Smalltalk-72  ·  Python interpreter  ·  arec edition ║
║  quit or Ctrl-D to exit                               ║
╚═══════════════════════════════════════════════════════╝
Kernel: if/then/else  for  repeat/done/again
        -  abs  min  max  between  null  not
Examples:
  3 + 4
  'hello, world' print
  @x <- 42. x print
  if (3 > 2) then ('yes' print) else ('no' print)
  to fact n (: n. (n = 0) => (^ 1). n * (fact (n - 1))). fact 6
  for i <- 1 to 5 do (i print. sp)
  to fib n (: n. (n <= 1) => (^ n). (fib (n-1)) + (fib (n-2))). fib 10
"""

def repl(alldefs_path=None):
    interp = Interpreter()
    if alldefs_path:
        load_kernel(interp, alldefs_path)
    print(BANNER)
    while True:
        try:
            line = input('ST72> ').strip()
        except (EOFError, KeyboardInterrupt):
            print('\nBye.'); break
        if not line: continue
        if line.lower() in ('quit', 'exit', 'bye'):
            print('Bye.'); break
        try:
            result = interp.run(line)
            if result is _PRINTED:
                sys.stdout.write('\n'); sys.stdout.flush()
            else:
                s = interp.show(result)
                if s is not None and s != 'nil':
                    print(s)
        except ReturnSignal as r:
            s = interp.show(r.value)
            if s and s != 'nil': print(s)
        except DoneSignal:
            pass
        except Exception as e:
            print(f'Error: {e}')


if __name__ == '__main__':
    path = sys.argv[1] if len(sys.argv) > 1 else None
    repl(path)

"""
Regression test suite for st72.py.
Runs all cases that have been verified through development sessions.
"""
import sys, io
from st72 import (Interpreter, GLOBALS, nil_obj, true_obj, false_obj,
                  tokenise, _PRINTED)

# -----------------------------------------------------------------------
# Test runner
# -----------------------------------------------------------------------

passed = failed = 0

def check(interp, src, expected_val=None, expected_out=None, label=None):
    global passed, failed
    name = label or src[:60]
    # Capture stdout
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        result = interp.run(src)
        got_val = interp.show(result) or 'nil'
    except Exception as e:
        sys.stdout = old
        failed += 1
        print(f"  ERR  {name!r}: {e}")
        return
    finally:
        sys.stdout = old
    got_out = buf.getvalue()

    ok = True
    if expected_val is not None and got_val != expected_val:
        ok = False
        print(f"  FAIL {name!r}: val={got_val!r} want {expected_val!r}")
    if expected_out is not None and got_out != expected_out:
        ok = False
        print(f"  FAIL {name!r}: out={got_out!r} want {expected_out!r}")
    if ok:
        passed += 1

def section(title):
    print(f"\n--- {title} ---")

# -----------------------------------------------------------------------
# Fresh interpreter for each independent group
# -----------------------------------------------------------------------

def fresh():
    return Interpreter()

# -----------------------------------------------------------------------
# Tokeniser
# -----------------------------------------------------------------------
section("Tokeniser")
it = fresh()
def tok(src): return [it.show(o) for o in tokenise(src)]

assert tok('3 + 4')        == ['3', '+', '4'];           passed += 1
assert tok('~~3')          == ['~~', '3'];                passed += 1
assert tok("'hi'")         == ["'hi'"];                   passed += 1
assert tok('(1 2)')        == ['(1 2)'];                  passed += 1
assert tok('@(a b)')       == ['@', '(a b)'];             passed += 1
assert tok('3 >= 2')       == ['3', '>=', '2'];           passed += 1
assert tok('3 <= 2')       == ['3', '<=', '2'];           passed += 1
assert tok('3 ~= 2')       == ['3', '~=', '2'];           passed += 1
assert tok('<-')           == ['<-'];                     passed += 1
assert tok('=>')           == ['=>'];                     passed += 1

# -----------------------------------------------------------------------
# Arithmetic
# -----------------------------------------------------------------------
section("Arithmetic")
it = fresh()
check(it, '3 + 4',           '7')
check(it, '3 - 1',           '2')
check(it, '3 * 4',           '12')
check(it, '10 / 3',          '3')
check(it, '10 mod 3',        '1')
check(it, '~~3',             '-3')
check(it, '0 - 5',           '-5')
check(it, '(1 + 2) * (3 + 4)', '21')

section("Operator precedence")
it = fresh()
check(it, '2 + 3 * 4',      '14')   # 2+(3*4)
check(it, '10 - 2 * 3',     '4')    # 10-(2*3)
check(it, '48 + 2 mod 10',  '50')   # 48+(2 mod 10)
check(it, '3 + 4 = 7',      'true') # (3+4)=7
check(it, '3 * 4 > 10',     'true') # (3*4)>10
check(it, '2 + 3 * 4 = 14', 'true')

# -----------------------------------------------------------------------
# Comparison
# -----------------------------------------------------------------------
section("Comparison")
it = fresh()
for src, exp in [
    ('3 = 3','true'), ('3 = 4','false'),
    ('3 ~= 4','true'), ('3 ~= 3','false'),
    ('3 < 4','true'),  ('4 < 3','false'),
    ('4 > 3','true'),  ('3 > 4','false'),
    ('3 <= 3','true'), ('4 <= 3','false'),
    ('3 >= 3','true'), ('2 >= 3','false'),
    ('0 = nil','false'), ('nil = nil','true'),
    ('nil ~= 0','true'), ('nil ~= nil','false'),
]:
    check(it, src, exp)

# -----------------------------------------------------------------------
# Boolean
# -----------------------------------------------------------------------
section("Boolean")
it = fresh()
for src, exp in [
    ('true and true','true'),  ('true and false','false'),
    ('false and true','false'),('false and false','false'),
    ('true or true','true'),   ('true or false','true'),
    ('false or true','true'),  ('false or false','false'),
    ('true not','false'), ('false not','true'),
]:
    check(it, src, exp)

# -----------------------------------------------------------------------
# Globals / assignment
# -----------------------------------------------------------------------
section("Assignment")
it = fresh()
check(it, '@x <- 42. x',        '42')
check(it, '@x <- ~~3. x',       '-3')
check(it, '@x <- true. x',      'true')
check(it, '@x <- false. x',     'false')
check(it, '@x <- nil. x',       'nil')
check(it, "@x <- 'hi'. x",      "'hi'")
check(it, '@x <- 10. @x <- x + 1. x', '11')

# -----------------------------------------------------------------------
# Kernel: - abs min max between null
# -----------------------------------------------------------------------
section("Kernel utilities")
it = fresh()
check(it, '- 5',            '-5')
check(it, '- ~~3',           '3')
check(it, 'abs 7',           '7')
check(it, 'abs ~~7',         '7')
check(it, 'min 3 9',         '3')
check(it, 'min 9 3',         '3')
check(it, 'max 3 9',         '9')
check(it, 'max 9 3',         '9')
check(it, 'between 1 10 5',  'true')
check(it, 'between 1 10 1',  'true')
check(it, 'between 1 10 10', 'true')
check(it, 'between 1 10 0',  'false')
check(it, 'between 1 10 11', 'false')
check(it, 'null nil',        'true')
check(it, 'null 0',          'false')
check(it, 'null false',      'false')
check(it, 'null true',       'false')

# -----------------------------------------------------------------------
# Kernel: if-then-else
# -----------------------------------------------------------------------
section("if-then-else")
it = fresh()
check(it, 'if (3 > 2) then (99)',             '99')
check(it, 'if (3 > 5) then (99)',             'false')
check(it, 'if (3 > 2) then (10) else (20)',   '10')
check(it, 'if (3 > 5) then (10) else (20)',   '20')
check(it, 'if (5 = 5) then (1 + 1)',          '2')
check(it, 'if (1 = 2) then (1 + 1)',          'false')
check(it, 'if true then (1) else (2)',        '1')
check(it, 'if false then (1) else (2)',       '2')

# -----------------------------------------------------------------------
# Colon fetch (: name)
# -----------------------------------------------------------------------
section("Colon fetch / function definitions")
it = fresh()
check(it, 'to sq n (: n. n * n). sq 7',                          '49')
check(it, 'to sq n (: n. n * n). sq ~~3',                        '9')
check(it, 'to add a b (: a. : b. a + b). add 3 4',               '7')
check(it, 'to id x (: x. x). id 42',                             '42')
check(it, 'to const x (: x. 99). const 0',                       '99')
check(it, 'to fact n (: n. (n = 0) => (^ 1). n * (fact (n-1))). fact 6', '720')
check(it, 'to fib n (: n. (n <= 1) => (^ n). (fib (n-1)) + (fib (n-2))). fib 10', '55')

# -----------------------------------------------------------------------
# Caret return
# -----------------------------------------------------------------------
section("Caret return (^)")
it = fresh()
check(it, 'to early x (: x. (x > 10) => (^ 99). x * 2). early 5',  '10')
check(it, 'to early x (: x. (x > 10) => (^ 99). x * 2). early 20', '99')
check(it, 'to sign n (: n. (n > 0) => (^ 1). (n < 0) => (^ ~~1). 0). sign 5',  '1')
check(it, 'to sign n (: n. (n > 0) => (^ 1). (n < 0) => (^ ~~1). 0). sign ~~5', '-1')
check(it, 'to sign n (: n. (n > 0) => (^ 1). (n < 0) => (^ ~~1). 0). sign 0',  '0')

# -----------------------------------------------------------------------
# ? keyword dispatch
# -----------------------------------------------------------------------
section("? keyword dispatch")
it = fresh()
check(it, "to greet (? formal => (^ 'Good day')). greet formal",       "'Good day'")
check(it, "to greet (? formal => (^ 'Good day')). greet",              'nil')
check(it, "to speak (? loud => (^ 'L'). ? soft => (^ 's'). 'n'). speak loud", "'L'")
check(it, "to speak (? loud => (^ 'L'). ? soft => (^ 's'). 'n'). speak soft", "'s'")
check(it, "to speak (? loud => (^ 'L'). ? soft => (^ 's'). 'n'). speak",      "'n'")

# -----------------------------------------------------------------------
# repeat / done / again
# -----------------------------------------------------------------------
section("repeat / done / again")
it = fresh()
check(it, '@n <- 0. repeat (@n <- n + 1. (n >= 5) => (done)). n',   '5')
check(it, '@n <- 0. repeat (@n <- n + 1. (n >= 1) => (done)). n',   '1')
check(it, '@s <- 0. @i <- 0. repeat (@i <- i + 1. (i > 3) => (done). @s <- s + i). s', '6')

# -----------------------------------------------------------------------
# for loop
# -----------------------------------------------------------------------
section("for loop")
it = fresh()
check(it, '@s <- 0. for i 5 do (@s <- s + i). s',                    '15')
check(it, '@s <- 0. for i to 5 do (@s <- s + i). s',                 '15')
check(it, '@s <- 0. for i <- 1 to 5 do (@s <- s + i). s',            '15')
check(it, '@s <- 0. for i <- 0 to 4 do (@s <- s + 1). s',            '5')
check(it, '@s <- 0. for i <- 1 to 9 by 2 do (@s <- s + i). s',       '25')
check(it, '@s <- 0. for i <- 5 to 1 by ~~1 do (@s <- s + i). s',     '15')
check(it, '@f <- 0. for i <- 1 to 100 do ((i*i > 50) => (@f <- i. done)). f', '8')
check(it, '@s <- 0. for i <- 3 to 1 do (@s <- s + 1). s',            '0')  # no iterations

# -----------------------------------------------------------------------
# Strings
# -----------------------------------------------------------------------
section("Strings")
it = fresh()
check(it, "'hello' length",         '5')
check(it, "'foo' + 'bar'",          "'foobar'")
check(it, "'hello' = 'hello'",      'true')
check(it, "'foo' = 'bar'",          'false')
check(it, "'hello' at 1",           '104')   # ord('h')
check(it, "'hello' at 5",           '111')   # ord('o')
check(it, "'' length",              '0')
check(it, "'a' + 'b' + 'c'",       "'abc'")

section("String print output")
it = fresh()
check(it, "'hello' print", 'nil', expected_out='hello')
check(it, 'disp <- 10',   'nil', expected_out='\n', label='newline via disp')

# -----------------------------------------------------------------------
# Vectors
# -----------------------------------------------------------------------
section("Vectors")
it = fresh()
check(it, '@v <- @(10 20 30). v length', '3')
check(it, '@v <- @(10 20 30). v at 1',  '10')
check(it, '@v <- @(10 20 30). v at 2',  '20')
check(it, '@v <- @(10 20 30). v at 3',  '30')
check(it, '@v <- @(). v length',        '0')
check(it, '@v <- @(42). v at 1',        '42')

# -----------------------------------------------------------------------
# eval method
# -----------------------------------------------------------------------
section("eval method")
it = fresh()
check(it, '@x <- 42. x eval',    '42')
check(it, '@x <- false. x eval', 'false')
check(it, '@x <- nil. x eval',   'nil')
check(it, "@x <- 'hi'. x eval",  "'hi'")
check(it, '@b <- @(3 + 4). b eval', '7')   # code vec eval runs it

# -----------------------------------------------------------------------
# Output: disp and nprint
# -----------------------------------------------------------------------
section("disp output")
it = fresh()
check(it, 'disp <- 65',  'nil', expected_out='A')
check(it, 'disp <- 48',  'nil', expected_out='0')
check(it, 'disp <- 13',  'nil', expected_out='\r')

section("nprint")
it = fresh()
check(it, 'nprint 0',    'nil', expected_out='')
check(it, 'nprint 1',    'nil', expected_out='1')
check(it, 'nprint 42',   'nil', expected_out='42')
check(it, 'nprint 100',  'nil', expected_out='100')
check(it, 'nprint 1234', 'nil', expected_out='1234')

# -----------------------------------------------------------------------
# SELF
# -----------------------------------------------------------------------
section("SELF")
it = fresh()
check(it, 'to ping (SELF chars print). ping', 'nil', expected_out='ping')

# -----------------------------------------------------------------------
# Quotefetch (:@)
# -----------------------------------------------------------------------
section("Quotefetch (:@name)")
it = fresh()
check(it, 'to getname x (:@x. x chars print). getname hello',
      'nil', expected_out='hello')
check(it, 'to id x (:@x. x). id (1 + 2)',   '(1 + 2)',
      label='quotefetch returns unevaluated vec')

# -----------------------------------------------------------------------
# Nested / complex programs
# -----------------------------------------------------------------------
section("Complex programs")
it = fresh()
# GCD
it.run('to gcd a b (: a. : b. (b = 0) => (^ a). gcd b (a mod b))')
check(it, 'gcd 48 18', '6')
check(it, 'gcd 100 75', '25')
check(it, 'gcd 7 13', '1')

# Power
it.run('to pow b e (: b. : e. (e = 0) => (^ 1). b * (pow b (e - 1)))')
check(it, 'pow 2 10', '1024')
check(it, 'pow 3 4',  '81')

# Count down with repeat+again
it.run('@cnt <- 5. @sum <- 0')
it.run('repeat ((cnt = 0) => (done). @sum <- sum + cnt. @cnt <- cnt - 1)')
check(it, 'sum', '15')

# -----------------------------------------------------------------------
# Additional tests to cover the 77% gaps
# -----------------------------------------------------------------------

section("Float and octal literals")
it = fresh()
check(it, '3.14',         '3.14',  label='float literal')
check(it, '0.5',          '0.5',   label='float zero-point')
check(it, '010',          '8',     label='octal 010 = 8')
check(it, '0177',         '127',   label='octal 0177 = 127')
check(it, '1.5 + 1.5',   '3.0',   label='float arithmetic')
check(it, '3.0 = 3.0',   'true',  label='float equality')

section("# quotefetch prefix")
it = fresh()
# # fetches unevaluated from CALLER stream (same as :@ but returns atom ref)
check(it, 'to getname (:@x. x chars print). getname hello',
      'nil', expected_out='hello', label=':@ unevaluated fetch')

section("Atom methods via method dispatch")
it = fresh()
check(it, '@a <- hello. a print', 'nil', expected_out='hello', label='atom print')
check(it, '@a <- hello. a chars', "'hello'",                    label='atom chars')
check(it, '@a <- hello. a eval',  'hello', label='atom eval (unbound returns atom)')
it.run('@greet <- 99')
check(it, '@a <- greet. a eval',  '99',   label='atom eval (bound)')

section("Vector print")
it = fresh()
check(it, '@v <- @(1 2 3). v print', 'nil',
      expected_out='(1 2 3)', label='vector print')

section("String printNl")
it = fresh()
check(it, "'hi' printNl", 'nil', expected_out='hi\n', label='string printNl')

section("Number print (float)")
it = fresh()
check(it, '3.14 print', 'nil', expected_out='3.14', label='float print')

section("disp <- string")
it = fresh()
check(it, "disp <- 'hi'", 'nil', expected_out='hi', label='disp <- string')

section("Global eq")
it = fresh()
check(it, '@a <- @(1 2). @b <- a. eq a b', 'true',  label='eq same object')
check(it, '@a <- @(1 2). @b <- @(1 2). eq a b', 'false', label='eq different objects')

section("Global print function")
it = fresh()
check(it, 'print 42',    'nil', expected_out='42',    label='print number')
check(it, "print 'hi'",  'nil', expected_out="'hi'",  label='print string')

section("Global error")
it = fresh()
try:
    it.run("error 'oops'")
    failed += 1; print("  FAIL error should raise")
except RuntimeError as e:
    assert 'oops' in str(e)
    passed += 1

section("again signal in repeat")
it = fresh()
it.run('@n <- 0. @skipped <- 0')
it.run('''repeat (
  @n <- n + 1.
  (n > 5) => (done).
  (n mod 2 = 0) => (again).
  @skipped <- skipped + 1)''')
check(it, 'skipped', '3', label='again skips even iterations')

section("again signal in for")
it = fresh()
it.run('@odds <- 0. for i 10 do ((i mod 2 = 0) => (again). @odds <- odds + 1)')
check(it, 'odds', '5', label='again in for skips evens')

section("for with start=stop (single iteration)")
it = fresh()
check(it, '@s <- 0. for i <- 3 to 3 do (@s <- s + i). s', '3', label='for single iter')

section("for with no iterations (start > stop, step > 0)")
it = fresh()
check(it, '@s <- 0. for i <- 5 to 3 do (@s <- s + 1). s', '0', label='for no iter')

section("Method dispatch – code vec method on class")
it = fresh()
it.run('to greet obj (:@obj. obj print)')
check(it, 'greet hello', 'nil', expected_out='hello', label='method via :@')

section("_do_assign with <- method (disp)")
it = fresh()
check(it, 'disp <- 72. disp <- 105', 'nil', expected_out='Hi', label='disp stream')

section("~~ on non-number")
it = fresh()
check(it, '~~nil', 'nil', label='~~ on nil returns nil')

section("show fallback for named objects")
it = fresh()
it.run('@x <- disp')
r = it.run('x')
assert it.show(r) in ('a disp', 'a dispclass', 'disp'), f"got {it.show(r)!r}"
passed += 1

section("Arec lookup – name not in any scope")
it = fresh()
r = it.run('unbound_atom_xyz')
# Returns the atom itself (unbound)
assert r.get('_name') == 'unbound_atom_xyz', f"got {it.show(r)!r}"
passed += 1

# -----------------------------------------------------------------------
# Final summary
# -----------------------------------------------------------------------
total = passed + failed
print(f"\n{'='*50}")
print(f"  {passed}/{total} passed  ({100*passed//total}%)" +
      ('  ALL OK' if failed == 0 else f'  {failed} FAILED'))
print(f"{'='*50}")
import sys; sys.exit(0 if failed == 0 else 1)

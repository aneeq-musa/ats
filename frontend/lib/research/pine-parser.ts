export type Expression =
  | { kind: 'number'; value: number }
  | { kind: 'string'; value: string }
  | { kind: 'name'; value: string }
  | { kind: 'call'; name: string; args: { key?: string; expression: Expression }[] }
  | { kind: 'history'; value: Expression; offset: Expression }
  | { kind: 'unary'; operator: string; value: Expression }
  | { kind: 'binary'; operator: string; left: Expression; right: Expression }
  | { kind: 'choose'; condition: Expression; yes: Expression; no: Expression };

export type Statement = { line: number; indent: number; text: string };

export function statements(source: string): Statement[] {
  if (source.length > 20000) throw new Error('Scripts can contain up to 20,000 characters.');
  const version = source.match(/^\s*\/\/@version\s*=\s*(\d+)/m)?.[1];
  if (version && version !== '5' && version !== '6')
    throw new Error('Use Pine Script version 5 or 6.');
  const result: Statement[] = [];
  let current: Statement | undefined;
  let depth = 0;
  for (const [i, raw] of source.split(/\r?\n/).entries()) {
    const text = raw
      .replace(
        /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\/\/.*$/g,
        (match, quoted) => quoted ?? '',
      )
      .trim();
    if (!text) continue;
    if (!current) current = { line: i + 1, indent: raw.match(/^\s*/)?.[0].length ?? 0, text };
    else current.text += ' ' + text;
    const syntax = text.replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g, '');
    for (const c of syntax) {
      if (c === '(' || c === '[') depth++;
      if (c === ')' || c === ']') depth--;
    }
    if (depth <= 0) {
      result.push(current);
      current = undefined;
    }
  }
  if (current) throw new Error(`Line ${current.line}: Unclosed parenthesis or bracket.`);
  if (result.length > 150) throw new Error('Scripts can contain up to 150 statements.');
  return result;
}

const precedence: Record<string, number> = {
  or: 1,
  and: 2,
  '==': 3,
  '!=': 3,
  '>': 3,
  '<': 3,
  '>=': 3,
  '<=': 3,
  '+': 4,
  '-': 4,
  '*': 5,
  '/': 5,
  '%': 5,
};

export function parseExpression(text: string): Expression {
  const tokens =
    text.match(
      /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[0-9a-fA-F]{6,8}\b|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*|==|!=|>=|<=|[^\s]/g,
    ) ?? [];
  if (tokens.length > 350) throw new Error('Expression is too long.');
  let at = 0;
  const peek = () => tokens[at];
  function expect(token: string) {
    if (tokens[at++] !== token) throw new Error(`Expected "${token}".`);
  }
  function primary(): Expression {
    const token = tokens[at++];
    if (token === 'not' || token === '-' || token === '+')
      return { kind: 'unary', operator: token, value: parse(6) };
    if (token === '(') {
      const result = parse(0);
      expect(')');
      return result;
    }
    if (token && /^["']/.test(token) && token.length > 1)
      return {
        kind: 'string',
        value: token
          .slice(1, -1)
          .replace(/\\(["'\\n])/g, (_, char) => (char === 'n' ? '\n' : char)),
      };
    if (token && /^(?:\d|\.\d)/.test(token)) return { kind: 'number', value: Number(token) };
    if (token && /^(?:[a-zA-Z_]|#)/.test(token)) {
      if (peek() !== '(') return { kind: 'name', value: token };
      at++;
      const args: Extract<Expression, { kind: 'call' }>['args'] = [];
      while (peek() !== ')') {
        let key: string | undefined;
        if (/^[a-zA-Z_]\w*$/.test(peek()) && tokens[at + 1] === '=') {
          key = tokens[at];
          at += 2;
        }
        args.push({ key, expression: parse(0) });
        if (peek() !== ',') break;
        at++;
      }
      expect(')');
      return { kind: 'call', name: token, args };
    }
    throw new Error(token ? `Unexpected token "${token}".` : 'Expected an expression.');
  }
  function parse(min: number): Expression {
    let value = primary();
    for (;;) {
      const next = peek();
      if (next === '[') {
        at++;
        const offset = parse(0);
        expect(']');
        value = { kind: 'history', value, offset };
      } else if (next === '?' && min === 0) {
        at++;
        const yes = parse(0);
        expect(':');
        value = { kind: 'choose', condition: value, yes, no: parse(0) };
      } else if (Object.hasOwn(precedence, next) && precedence[next] >= min) {
        at++;
        value = {
          kind: 'binary',
          operator: next,
          left: value,
          right: parse(precedence[next] + 1),
        };
      } else return value;
    }
  }
  const result = parse(0);
  if (at < tokens.length) throw new Error(`Unexpected token "${peek()}".`);
  return result;
}

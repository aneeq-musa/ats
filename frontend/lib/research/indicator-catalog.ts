import 'server-only';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Study } from './studies';

function isStudy(value: unknown): value is Study {
  if (typeof value !== 'object' || !value) return false;
  const row = value as Record<string, unknown>;
  return (
    [row.id, row.name, row.short, row.group, row.study].every(
      (item) => typeof item === 'string' && item.trim().length > 0 && item.length <= 100,
    ) &&
    typeof row.color === 'string' &&
    /^#[\da-f]{6}$/i.test(row.color) &&
    (row.defaultVisible === undefined || typeof row.defaultVisible === 'boolean') &&
    (row.multiplier === undefined ||
      (typeof row.multiplier === 'number' && Number.isFinite(row.multiplier) && row.multiplier > 0)) &&
    (row.length === undefined ||
      (typeof row.length === 'number' &&
        Number.isInteger(row.length) &&
        row.length >= 1 &&
        row.length <= 250))
  );
}

export async function loadIndicatorCatalog(): Promise<Study[]> {
  try {
    const file =
      process.env.ATS_INDICATOR_CATALOG || join(process.cwd(), 'data', 'indicators.json');
    const rows: unknown = JSON.parse(await readFile(file, 'utf8'));
    if (
      !Array.isArray(rows) ||
      !rows.every(isStudy) ||
      new Set(rows.map((row) => row.id)).size !== rows.length
    )
      throw new Error('Invalid indicator catalog.');
    return rows;
  } catch {
    console.error('Could not load the ATS indicator catalog.');
    return [];
  }
}

// The built-in indicator definitions, read from the files that seed the database.
import { readdirSync, readFileSync } from 'node:fs';

const directory = new URL('../../backend/src/atsdata/stores/postgres/catalog/', import.meta.url);

export const catalog = readdirSync(directory)
  .filter((file) => file.endsWith('.json'))
  .map((file) => {
    const id = file.slice(0, -5);
    const meta = JSON.parse(readFileSync(new URL(file, directory), 'utf8'));
    return { id, ...meta, formula: readFileSync(new URL(`${id}.pine`, directory), 'utf8').trim() };
  })
  .sort((a, b) => a.order - b.order);

export const indicator = (id) => catalog.find((row) => row.id === id);

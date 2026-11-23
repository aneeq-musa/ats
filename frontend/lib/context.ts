import type { Source } from './market';
export type ContextSection<T> = {
  rows: T[];
  status: string;
  warnings: string[];
  sources: Source[];
  truncated: boolean;
};
export type Article = {
  headline: string;
  url: string | null;
  date: string;
  publisher: string;
  provider: string;
};
export type Fact = { concept: string; value: number; unit: string; period: string };
export type Context = {
  news: ContextSection<Article>;
  related: ContextSection<Article>;
  facts: ContextSection<Fact>;
};

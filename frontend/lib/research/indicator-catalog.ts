import 'server-only';

import { readIndicatorCatalog } from '../client';
import type { Study } from './studies';

export async function loadIndicatorCatalog(): Promise<Study[]> {
  try {
    return await readIndicatorCatalog<Study[]>();
  } catch (error) {
    console.error('Could not load the ATS indicator catalog.', error);
    return [];
  }
}

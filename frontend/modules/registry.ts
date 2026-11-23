export const modules = {
  workbench: {
    label: 'Market workbench',
    path: '/',
    description: 'Explore historical price action and trading volume.',
  },
  strategy: {
    label: 'Strategy builder',
    path: '/strategy',
    description: 'Plot indicators and test Pine scripts or visual rules on historical candles.',
  },
  validation: {
    label: 'Validation',
    path: '/validation',
    description: 'Test saved rules on later prices and compare the results after trading costs.',
  },
} as const;
export type ModuleId = keyof typeof modules;

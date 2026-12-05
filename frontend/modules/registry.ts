export const modules = {
  workbench: {
    label: 'Market workbench',
    path: '/',
    description: 'Historical price action and trading volume',
  },
  strategy: {
    label: 'Strategy builder',
    path: '/strategy',
    description: 'Indicators, Pine scripts and visual rules on historical candles',
  },
  validation: {
    label: 'Validation',
    path: '/validation',
    description: 'Saved rules on later prices, after trading costs',
  },
} as const;
export type ModuleId = keyof typeof modules;

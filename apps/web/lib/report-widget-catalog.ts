// The approved catalog in design.md. grouped-bar is retained for existing saved definitions.
export const widgetLabels = {
  line: 'نمودار خطی',
  'stacked-area': 'مساحتی انباشته',
  'range-band': 'بازه‌ای',
  combo: 'ترکیبی خط و ستون',
  column: 'ستونی',
  'ranked-bar': 'میله‌ای رتبه‌بندی',
  'grouped-column': 'ستونی گروهی',
  'stacked-bar': 'میله‌ای انباشته',
  'percent-stacked': 'انباشتهٔ درصدی',
  waterfall: 'آبشاری',
  pareto: 'پارتو',
  bump: 'تغییر رتبه',
  'small-multiples': 'نمودار‌های کوچک',
  matrix: 'ماتریس حرارتی',
  calendar: 'تقویم حرارتی',
  scatter: 'پراکندگی',
  bubble: 'حبابی',
  histogram: 'هیستوگرام',
  box: 'جعبه‌ای',
  dumbbell: 'دمبلی',
  bullet: 'مقایسه با هدف',
  treemap: 'نقشهٔ درختی',
  sunburst: 'خورشیدی',
  sankey: 'سانکی',
  funnel: 'قیفی',
  donut: 'حلقه‌ای',
  timeline: 'خط زمانی',
  map: 'نقشهٔ استان‌ها',
  'diverging-bar': 'میله‌ای واگرا',
  radar: 'راداری',
  metric: 'کارت شاخص',
  table: 'جدول داده‌ها',
  'grouped-bar': 'میله‌ای گروهی',
} as const;
export type WidgetChart = keyof typeof widgetLabels;
export const widgetOptions = Object.entries(widgetLabels).filter(([value]) => value !== 'grouped-bar').map(([value, label]) => ({ value, label }));
export const chartLabel = (chart: string) => widgetLabels[chart as WidgetChart] ?? chart;
export const timeCharts = new Set<string>(['line', 'stacked-area', 'range-band', 'calendar', 'bump', 'small-multiples']);
export const pairedCharts = new Set<string>(['matrix', 'sankey', 'sunburst', 'funnel', 'bump']);
export const singleMeasureCharts = new Set<string>(['ranked-bar', 'diverging-bar', 'waterfall', 'pareto', 'bump', 'matrix', 'calendar', 'histogram', 'box', 'treemap', 'sunburst', 'sankey', 'funnel', 'donut', 'timeline', 'map']);
export const exactMeasureCharts: Record<string, number> = { scatter: 2, dumbbell: 2, bullet: 2, bubble: 3, radar: 3 };
export const chartMeasures: Record<string, number> = { scatter: 2, bubble: 3, dumbbell: 2, combo: 2, bullet: 2, 'range-band': 2 };

// Names correspond to the shapeName property of the locally served geoBoundaries IRN ADM1 geometry.
export const provinces = {
  'East Azerbaijan': 'آذربایجان شرقی', 'West Azerbaijan': 'آذربایجان غربی', Ardabil: 'اردبیل', Isfahan: 'اصفهان', Alborz: 'البرز', Ilam: 'ایلام', Bushehr: 'بوشهر', Tehran: 'تهران', 'Chaharmahal and Bakhtiari': 'چهارمحال و بختیاری', 'South Khorasan': 'خراسان جنوبی', 'Razavi Khorasan': 'خراسان رضوی', 'North Khorasan': 'خراسان شمالی', Khuzestan: 'خوزستان', Zanjan: 'زنجان', Semnan: 'سمنان', 'Sistan and Baluchestan': 'سیستان و بلوچستان', Fars: 'فارس', Qazvin: 'قزوین', Qom: 'قم', Kurdistan: 'کردستان', Kerman: 'کرمان', Kermanshah: 'کرمانشاه', 'Kohgiluyeh and Boyer-Ahmad': 'کهگیلویه و بویراحمد', Golestan: 'گلستان', Gilan: 'گیلان', Lorestan: 'لرستان', Mazandaran: 'مازندران', Markazi: 'مرکزی', Hormozgan: 'هرمزگان', Hamadan: 'همدان', Yazd: 'یزد',
} as const;
export const provinceOptions = Object.entries(provinces).map(([value, label]) => ({ value, label }));
export const provinceLabel = (region: string) => provinces[region as keyof typeof provinces] ?? region;

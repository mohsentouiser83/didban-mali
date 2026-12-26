import { bars, bump, pareto, pointPlot, trends } from './studio-cartesian';
import { boxPlot, comparison, heatmap, histogram, mapChart, proportions, radar, timeline, waterfall } from './studio-special';
import { chartBase, chartContext, pointDescription, type ChartModel, type ChartTheme } from './studio-chart-model';
import type { StudioDataset, StudioWidget } from '@/lib/api/report-studio';

export function buildStudioChart(dataset: StudioDataset, widget: StudioWidget, theme: ChartTheme): ChartModel {
  const ctx = chartContext(dataset, widget, theme);
  let model: ChartModel;
  switch (dataset.chart) {
    case 'line': case 'stacked-area': case 'range-band': case 'combo': case 'small-multiples': model = trends(ctx); break;
    case 'column': case 'ranked-bar': case 'grouped-bar': case 'grouped-column': case 'stacked-bar': case 'percent-stacked': case 'diverging-bar': model = bars(ctx); break;
    case 'scatter': case 'bubble': model = pointPlot(ctx); break;
    case 'waterfall': model = waterfall(ctx); break;
    case 'pareto': model = pareto(ctx); break;
    case 'bump': model = bump(ctx); break;
    case 'matrix': case 'calendar': model = heatmap(ctx); break;
    case 'histogram': model = histogram(ctx); break;
    case 'box': model = boxPlot(ctx); break;
    case 'dumbbell': case 'bullet': model = comparison(ctx); break;
    case 'treemap': case 'sunburst': case 'sankey': case 'funnel': case 'donut': model = proportions(ctx); break;
    case 'timeline': model = timeline(ctx); break;
    case 'map': model = mapChart(ctx); break;
    case 'radar': model = radar(ctx); break;
    default: return { limitation: 'این نوع نمایش به نمودار نیاز ندارد.' };
  }
  return model.option ? {
    ...model, option: { ...chartBase(ctx), ...model.option },
    describe: item => pointDescription(ctx, item),
  } : model;
}

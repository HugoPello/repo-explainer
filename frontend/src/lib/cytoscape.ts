import cytoscape from 'cytoscape';
import type { Core, ElementDefinition, LayoutOptions, StylesheetStyle } from 'cytoscape';
import dagre from 'cytoscape-dagre';
import fcose from 'cytoscape-fcose';

let registered = false;

export function getCytoscape() {
  if (!registered) {
    cytoscape.use(dagre);
    cytoscape.use(fcose);
    registered = true;
  }
  return cytoscape;
}

export type { Core, ElementDefinition, LayoutOptions, StylesheetStyle };

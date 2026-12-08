import { createRoot } from "react-dom/client";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "maplibre-gl/dist/maplibre-gl.css";

import { Planner } from "./planner/planner";
import "./styles.css";

createRoot(document.getElementById("root")!).render(<Planner />);

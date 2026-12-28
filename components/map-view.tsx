"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type GeoJSONSource, type Map as MapLibreMap } from "maplibre-gl";
import { Crosshair, Expand, Heart, LocateFixed, X } from "lucide-react";
import { ReserveLink } from "./booking-view";
import { DealNote } from "./deal-view";
import { VERDICT_LABELS, verdictOf } from "@/lib/deals";
import type { Feature, FeatureCollection, Point, Polygon } from "geojson";
import type { LocationPoint, Restaurant } from "@/lib/types";
import {
  displayHealthGrade,
  formatDistance,
  isNearNewYork,
  healthGradeClass,
  imageFor,
  longitudeOf,
  mealPrices,
} from "@/lib/explorer";

type MapViewProps = {
  restaurants: Restaurant[];
  selected: Restaurant | null;
  hoveredSlug: string | null;
  userLocation: LocationPoint | null;
  maxDistance: number | null;
  saved: Set<string>;
  onSelect: (slug: string | null) => void;
  onOpenDetails: (restaurant: Restaurant) => void;
  onRequestLocation: () => void;
  onToggleSaved: (slug: string) => void;
  layoutKey: string;
};

/** The list shown for places that share a building, which zooming cannot separate. */
function stackList(places: PointProperties[], onPick: (slug: string) => void): HTMLElement {
  const list = document.createElement("ul");
  list.className = "map-stack";
  for (const place of places) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    const dot = document.createElement("i");
    dot.style.background = PIN_COLORS[place.verdict as keyof typeof PIN_COLORS] ?? PIN_COLORS.other;
    button.type = "button";
    button.append(dot, place.name);
    button.addEventListener("click", () => onPick(place.slug));
    item.append(button);
    list.append(item);
  }
  return list;
}

type PointProperties = {
  slug: string;
  name: string;
  neighborhood: string;
  verdict: string;
};

// Colors double as the legend; "worth booking" pins are also larger.
const PIN_COLORS = { book: "#1d7a4a", catch: "#c27803", skip: "#c4281a", other: "#6b7079" };
const LEGEND: Array<[string, string]> = [
  [PIN_COLORS.book, VERDICT_LABELS.book],
  [PIN_COLORS.catch, VERDICT_LABELS.catch],
  [PIN_COLORS.other, "Mixed or not reviewed"],
  [PIN_COLORS.skip, VERDICT_LABELS.skip],
];

// Zoomed out, pins are gathered into large groups. From here in, every place gets
// its own pin and only pins that would cover each other are grouped.
const SPLIT_ZOOM = 12.3;

// Close enough to read the streets within a ten-minute walk or so.
const NEARBY_ZOOM = 14.6;

const NYC_BOUNDS: [[number, number], [number, number]] = [
  [-74.27, 40.49],
  [-73.68, 40.93],
];

function toFeatureCollection(
  restaurants: Restaurant[],
): FeatureCollection<Point, PointProperties> {
  const features: Array<Feature<Point, PointProperties>> = [];
  for (const restaurant of restaurants) {
    const lon = longitudeOf(restaurant);
    if (!restaurant.coordinates || lon === null) continue;
    features.push({
      type: "Feature",
      geometry: {
        type: "Point",
        coordinates: [lon, restaurant.coordinates.lat],
      },
      properties: {
        slug: restaurant.slug,
        name: restaurant.name,
        neighborhood: restaurant.neighborhood,
        verdict: verdictOf(restaurant),
      },
    });
  }
  return { type: "FeatureCollection", features };
}

function radiusPolygon(
  center: LocationPoint,
  radiusMiles: number,
): FeatureCollection<Polygon> {
  const points = 96;
  const earthRadiusMiles = 3958.8;
  const angularDistance = radiusMiles / earthRadiusMiles;
  const lat = (center.lat * Math.PI) / 180;
  const lon = (center.lon * Math.PI) / 180;
  const coordinates: number[][] = [];
  for (let index = 0; index <= points; index += 1) {
    const bearing = (index / points) * Math.PI * 2;
    const targetLat = Math.asin(
      Math.sin(lat) * Math.cos(angularDistance) +
        Math.cos(lat) * Math.sin(angularDistance) * Math.cos(bearing),
    );
    const targetLon =
      lon +
      Math.atan2(
        Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(lat),
        Math.cos(angularDistance) - Math.sin(lat) * Math.sin(targetLat),
      );
    coordinates.push([
      (targetLon * 180) / Math.PI,
      (targetLat * 180) / Math.PI,
    ]);
  }
  return {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: {},
        geometry: { type: "Polygon", coordinates: [coordinates] },
      },
    ],
  };
}

function pointAt(lon: number, lat: number): FeatureCollection<Point> {
  return {
    type: "FeatureCollection",
    features: [
      { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [lon, lat] } },
    ],
  };
}

const NO_POINTS: FeatureCollection<Point> = { type: "FeatureCollection", features: [] };

function emptyPolygons(): FeatureCollection<Polygon> {
  return { type: "FeatureCollection", features: [] };
}

export default function MapView({
  restaurants,
  selected,
  hoveredSlug,
  userLocation,
  maxDistance,
  saved,
  onSelect,
  onOpenDetails,
  onRequestLocation,
  onToggleSaved,
  layoutKey,
}: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const onSelectRef = useRef(onSelect);
  // Data that arrives before the style has loaded must wait for it.
  const [ready, setReady] = useState(false);
  const geojson = useMemo(() => toFeatureCollection(restaurants), [restaurants]);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  const fitResults = useCallback(() => {
    const map = mapRef.current;
    if (!map) return;
    const points = geojson.features;
    if (!points.length) return;
    if (points.length === 1) {
      const [longitude, latitude] = points[0].geometry.coordinates;
      map.flyTo({ center: [longitude, latitude], zoom: 14, essential: true });
      return;
    }
    const bounds = new maplibregl.LngLatBounds();
    points.forEach((feature) => {
      const [longitude, latitude] = feature.geometry.coordinates;
      bounds.extend([longitude, latitude]);
    });
    map.fitBounds(bounds, {
      padding: { top: 86, right: 54, bottom: selected ? 250 : 70, left: 54 },
      maxZoom: 13.4,
      duration: 650,
    });
  }, [geojson, selected]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: `https://tiles.openfreemap.org/styles/${dark ? "dark" : "positron"}`,
      center: [-73.9776, 40.724],
      zoom: 10.4,
      minZoom: 9,
      maxZoom: 18,
      maxBounds: NYC_BOUNDS,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    map.on("load", () => {
      const countBook: maplibregl.GeoJSONSourceSpecification["clusterProperties"] = {
        book: ["+", ["case", ["==", ["get", "verdict"], "book"], 1, 0]],
      };
      map.addSource("restaurants-far", {
        type: "geojson",
        data: geojson,
        cluster: true,
        clusterMaxZoom: 14,
        clusterRadius: 44,
        clusterProperties: countBook,
      });
      map.addSource("restaurants", {
        type: "geojson",
        data: geojson,
        cluster: true,
        maxzoom: 19,
        clusterMaxZoom: 18,
        clusterRadius: 11,
        clusterProperties: countBook,
      });
      map.addSource("highlight", { type: "geojson", data: NO_POINTS });
      map.addSource("user-location", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });
      map.addSource("user-radius", {
        type: "geojson",
        data: emptyPolygons(),
      });

      map.addLayer({
        id: "user-radius-fill",
        type: "fill",
        source: "user-radius",
        paint: { "fill-color": "#246bfe", "fill-opacity": 0.08 },
      });
      map.addLayer({
        id: "user-radius-line",
        type: "line",
        source: "user-radius",
        paint: {
          "line-color": "#246bfe",
          "line-width": 1.5,
          "line-dasharray": [3, 2],
          "line-opacity": 0.65,
        },
      });
      // Added before the pins so a name never hides one.
      map.addLayer({
        id: "restaurant-names",
        type: "symbol",
        source: "restaurants",
        minzoom: 13.2,
        filter: ["!", ["has", "point_count"]],
        layout: {
          "text-field": ["get", "name"],
          "text-font": ["Noto Sans Regular"],
          "text-size": ["interpolate", ["linear"], ["zoom"], 13, 11, 15, 12.5],
          "symbol-sort-key": ["match", ["get", "verdict"], "book", 0, "catch", 1, 2],
          "text-offset": [0, 0.9],
          "text-anchor": "top",
          "text-max-width": 9,
          "text-optional": true,
        },
        paint: {
          "text-color": dark ? "#f3f3f1" : "#1b1c1f",
          "text-halo-color": dark ? "#17181b" : "#ffffff",
          "text-halo-width": 1.5,
        },
      });
      const groupPaint = (radius: maplibregl.CircleLayerSpecification["paint"]) => ({
        "circle-color": ["step", ["get", "point_count"], "#5a5f69", 25, "#454952", 80, "#31343b"],
        "circle-stroke-width": 2,
        "circle-stroke-color": ["case", [">", ["get", "book"], 0], "#35b374", "#ffffff"],
        ...radius,
      }) as maplibregl.CircleLayerSpecification["paint"];
      for (const [id, source, range, radius, textSize] of [
        ["clusters-far", "restaurants-far", { maxzoom: SPLIT_ZOOM },
          ["step", ["get", "point_count"], 18, 25, 22, 80, 28], 12],
        ["clusters", "restaurants", { minzoom: SPLIT_ZOOM },
          ["step", ["get", "point_count"], 9.5, 10, 12], 11],
      ] as const) {
        map.addLayer({
          id,
          type: "circle",
          source,
          ...range,
          filter: ["has", "point_count"],
          paint: groupPaint({
            "circle-radius": radius as unknown as maplibregl.ExpressionSpecification,
          }),
        });
        map.addLayer({
          id: `${id}-count`,
          type: "symbol",
          source,
          ...range,
          filter: ["has", "point_count"],
          layout: {
            "text-field": ["get", "point_count_abbreviated"],
            "text-font": ["Noto Sans Regular"],
            "text-size": textSize,
            "text-allow-overlap": true,
          },
          paint: { "text-color": "#ffffff" },
        });
      }
      for (const [id, source, range] of [
        ["points-far", "restaurants-far", { maxzoom: SPLIT_ZOOM }],
        ["restaurant-points", "restaurants", { minzoom: SPLIT_ZOOM }],
      ] as const) {
        map.addLayer({
          id,
          type: "circle",
          source,
          ...range,
          filter: ["!", ["has", "point_count"]],
          layout: {
            // Draw the places worth booking on top.
            "circle-sort-key": ["match", ["get", "verdict"], "book", 2, "catch", 1, 0],
          },
          paint: {
            "circle-radius": [
              "interpolate", ["linear"], ["zoom"],
              12, ["match", ["get", "verdict"], "book", 6.5, 4.5],
              14.5, ["match", ["get", "verdict"], "book", 9, 6.5],
            ],
            "circle-color": [
              "match", ["get", "verdict"],
              "book", PIN_COLORS.book,
              "catch", PIN_COLORS.catch,
              "skip", PIN_COLORS.skip,
              PIN_COLORS.other,
            ],
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 12, 1.25, 14.5, 2],
          },
        });
      }
      map.addLayer({
        id: "highlight-ring",
        type: "circle",
        source: "highlight",
        paint: {
          "circle-radius": 13,
          "circle-color": "rgba(210,52,34,0.22)",
          "circle-stroke-color": "#d23422",
          "circle-stroke-width": 3,
        },
      });
      map.addLayer({
        id: "user-location-halo",
        type: "circle",
        source: "user-location",
        paint: { "circle-radius": 14, "circle-color": "rgba(36,107,254,0.16)" },
      });
      map.addLayer({
        id: "user-location-point",
        type: "circle",
        source: "user-location",
        paint: {
          "circle-radius": 6,
          "circle-color": "#246bfe",
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2.5,
        },
      });

      const stackPopup = new maplibregl.Popup({ closeButton: false, maxWidth: "280px", offset: 12 });
      for (const layer of ["clusters-far", "clusters"]) {
        map.on("click", layer, async (event) => {
          const feature = event.features?.[0];
          const clusterId = feature?.properties?.cluster_id;
          if (!feature || clusterId === undefined) return;
          const source = map.getSource(feature.source) as GeoJSONSource;
          const center = (feature.geometry as Point).coordinates as [number, number];
          const zoom = await source.getClusterExpansionZoom(clusterId);
          if (zoom <= 17) {
            map.easeTo({ center, zoom: Math.max(zoom, map.getZoom() + 1) });
            return;
          }
          const leaves = await source.getClusterLeaves(clusterId, 50, 0);
          const places = leaves.map((leaf) => leaf.properties as PointProperties);
          stackPopup
            .setLngLat(center)
            .setDOMContent(
              stackList(places, (slug) => {
                stackPopup.remove();
                onSelectRef.current(slug);
              }),
            )
            .addTo(map);
        });
      }
      for (const layer of ["points-far", "restaurant-points"]) {
        map.on("click", layer, (event) => {
          const slug = event.features?.[0]?.properties?.slug;
          if (slug) onSelectRef.current(slug);
        });
      }
      for (const layer of ["clusters-far", "clusters", "points-far", "restaurant-points"]) {
        map.on("mouseenter", layer, () => {
          map.getCanvas().style.cursor = "pointer";
        });
        map.on("mouseleave", layer, () => {
          map.getCanvas().style.cursor = "";
        });
      }
      map.resize();
      setReady(true);
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
    // Map initialization intentionally happens only once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    for (const id of ["restaurants-far", "restaurants"]) {
      (map.getSource(id) as GeoJSONSource | undefined)?.setData(geojson);
    }
  }, [geojson, ready]);

  // Hovering a card only marks its pin; the map moves when a place is chosen.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const target =
      restaurants.find((restaurant) => restaurant.slug === hoveredSlug) ?? selected;
    const lon = target ? longitudeOf(target) : null;
    (map.getSource("highlight") as GeoJSONSource | undefined)?.setData(
      target?.coordinates && lon !== null ? pointAt(lon, target.coordinates.lat) : NO_POINTS,
    );
  }, [hoveredSlug, ready, restaurants, selected]);

  // Depend on the place, not the object: distances rebuild it when a location arrives.
  const selectedLat = selected?.coordinates?.lat ?? null;
  const selectedLon = selected ? longitudeOf(selected) : null;
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || selectedLat === null || selectedLon === null) return;
    map.easeTo({
      center: [selectedLon, selectedLat],
      zoom: Math.max(map.getZoom(), 14),
      offset: [0, -70],
      duration: 550,
    });
  }, [ready, selectedLat, selectedLon]);

  // Every "Near me" press sets a new location, so this also brings the map back.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !userLocation) return;
    if (!isNearNewYork(userLocation)) return;
    const center: [number, number] = [userLocation.lon, userLocation.lat];
    if (!map.getContainer().clientWidth) {
      map.jumpTo({ center, zoom: NEARBY_ZOOM });
    } else if (maxDistance) {
      const bounds = new maplibregl.LngLatBounds();
      for (const ring of radiusPolygon(userLocation, maxDistance).features[0].geometry.coordinates) {
        ring.forEach(([lon, lat]) => bounds.extend([lon, lat]));
      }
      map.fitBounds(bounds, { padding: 30, duration: 900 });
    } else {
      map.flyTo({ center, zoom: NEARBY_ZOOM, duration: 1200 });
    }
  }, [maxDistance, ready, userLocation]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const locationData = userLocation
      ? pointAt(userLocation.lon, userLocation.lat)
      : NO_POINTS;
    (map.getSource("user-location") as GeoJSONSource | undefined)?.setData(locationData);
    (map.getSource("user-radius") as GeoJSONSource | undefined)?.setData(
      userLocation && maxDistance
        ? radiusPolygon(userLocation, maxDistance)
        : emptyPolygons(),
    );
  }, [ready, userLocation, maxDistance]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const frame = window.requestAnimationFrame(() => map.resize());
    return () => window.cancelAnimationFrame(frame);
  }, [layoutKey]);

  const selectedImage = selected ? imageFor(selected) : null;

  return (
    <section className="map-shell" aria-label="Restaurant map">
      <div ref={containerRef} className="map-canvas" />
      <div className="map-actions">
        <button type="button" onClick={onRequestLocation} className="button">
          {userLocation ? <LocateFixed size={16} /> : <Crosshair size={16} />}
          Near me
        </button>
        <button type="button" onClick={fitResults} className="button">
          <Expand size={16} /> Show all {restaurants.length}
        </button>
      </div>

      {selected ? null : (
        <ul className="map-legend" aria-label="Pin colors">
          {LEGEND.map(([color, text]) => (
            <li key={text}><i style={{ background: color }} /> {text}</li>
          ))}
          <li><i className="has-book" /> Group with a place worth booking</li>
        </ul>
      )}

      {selected ? (
        <article className="map-card">
          {selectedImage ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={`${selectedImage}?w=320&fm=webp&q=70`} alt="" />
          ) : null}
          <div>
            <h3>{selected.name}</h3>
            {selected.deal ? <DealNote deal={selected.deal} /> : null}
            <p>
              {[selected.cuisines[0], selected.neighborhood].filter(Boolean).join(" · ")}
              {selected.distanceMiles !== undefined
                ? ` · ${formatDistance(selected.distanceMiles)}`
                : ""}
            </p>
            <p>
              {(["lunch", "dinner"] as const)
                .map((meal) => [meal, mealPrices(selected, meal)] as const)
                .filter(([, prices]) => prices.length)
                .map(([meal, prices]) => `${meal === "lunch" ? "Lunch" : "Dinner"} $${prices.join(" / $")}`)
                .join(", ")}
            </p>
            {selected.healthInspection ? (
              <span className={`grade ${healthGradeClass(selected.healthInspection.grade)}`}>
                {displayHealthGrade(selected.healthInspection.grade)}
              </span>
            ) : null}
            <div className="map-card-actions">
              <button type="button" className="button button-primary" onClick={() => onOpenDetails(selected)}>
                Details
              </button>
              {selected.booking ? <ReserveLink booking={selected.booking} name={selected.name} /> : null}
              <button
                type="button"
                className={`button ${saved.has(selected.slug) ? "is-saved" : ""}`}
                onClick={() => onToggleSaved(selected.slug)}
                aria-pressed={saved.has(selected.slug)}
                aria-label={`Save ${selected.name}`}
              >
                <Heart size={16} fill={saved.has(selected.slug) ? "currentColor" : "none"} />
              </button>
            </div>
          </div>
          <button type="button" className="icon-button" onClick={() => onSelect(null)} aria-label="Close preview">
            <X size={17} />
          </button>
        </article>
      ) : null}
    </section>
  );
}

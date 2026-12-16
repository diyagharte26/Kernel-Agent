import React from "react";
import type { TransitionPresentation, TransitionPresentationComponentProps } from "@remotion/transitions";
import { AbsoluteFill, interpolate } from "remotion";
import { clamp } from "../theme";

type Props = { depth?: number };

/* The outgoing scene pushes towards the viewer and dissolves into a blur; the next one resolves out of depth. */
const ZoomBlur: React.FC<TransitionPresentationComponentProps<Props>> = ({ children, presentationDirection, presentationProgress: p, passedProps }) => {
  const depth = passedProps.depth ?? 0.12;
  const entering = presentationDirection === "entering";
  const style: React.CSSProperties = entering
    ? {
        opacity: interpolate(p, [0.15, 0.75], [0, 1], clamp),
        scale: String(interpolate(p, [0, 1], [1 - depth, 1])),
        filter: `blur(${interpolate(p, [0, 0.8], [18, 0], clamp)}px)`,
      }
    : {
        opacity: interpolate(p, [0.1, 0.7], [1, 0], clamp),
        scale: String(interpolate(p, [0, 1], [1, 1 + depth * 1.6])),
        filter: `blur(${interpolate(p, [0.05, 0.8], [0, 22], clamp)}px)`,
      };
  return <AbsoluteFill style={style}>{children}</AbsoluteFill>;
};

export const zoomBlur = (props: Props = {}): TransitionPresentation<Props> => ({ component: ZoomBlur, props });

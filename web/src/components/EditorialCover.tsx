import { useEffect, useState } from "react";
import { safeSourceUrl } from "../data";
import type { CziStory } from "../types";

interface CoverProps {
  story: CziStory;
  className?: string;
}

export function EditorialCover({ story, className = "" }: CoverProps) {
  const cover = story.cover;
  return (
    <div
      className={`czi-cover czi-cover--${cover.accent} czi-cover--pattern-${cover.pattern} ${className}`.trim()}
      role="img"
      aria-label={`CZI editorial cover for ${story.title}`}
      data-cover-serial={cover.serial}
    >
      <div className="czi-cover__texture" aria-hidden="true" />
      <div className="czi-cover__top">
        <span>CZI / CYBERZRO INTELLIGENCE</span>
        <span>{story.beat}</span>
      </div>
      <div className="czi-cover__monogram" aria-hidden="true">{cover.monogram}</div>
      <div className="czi-cover__bottom">
        <span>SOURCE FILING / {cover.watermark}</span>
        <span>{cover.serial}</span>
      </div>
    </div>
  );
}

interface StoryVisualProps extends CoverProps {
  eager?: boolean;
  onFallback?: () => void;
}

export function StoryVisual({ story, className = "", eager = false, onFallback }: StoryVisualProps) {
  const [failed, setFailed] = useState(false);
  const source = story.imageUrl ? safeSourceUrl(story.imageUrl) : null;
  useEffect(() => setFailed(false), [story.id, source]);
  const fallback = () => {
    setFailed(true);
    onFallback?.();
  };
  if (!source || failed) return <EditorialCover story={story} className={className} />;
  return (
    <div className={`czi-image-frame ${className}`.trim()}>
      <img
        src={source}
        alt=""
        loading={eager ? "eager" : "lazy"}
        decoding="async"
        fetchPriority={eager ? "high" : "auto"}
        referrerPolicy="no-referrer"
        onError={fallback}
        onLoad={(event) => {
          if (event.currentTarget.naturalWidth === 0) fallback();
        }}
      />
    </div>
  );
}

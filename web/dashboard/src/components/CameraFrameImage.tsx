import { useEffect, useState } from 'react';
import type { CameraFeedFrame } from '../models/types';

/** Receives adapter-owned JPEG bytes, not a remote URL. No fetch, cache or camera.
 * Only the current object URL exists; replacement, Stop and unmount revoke it. */
export function CameraFrameImage({ frame, description = 'Latest authorized iPhone camera frame' }: { frame: CameraFeedFrame; description?: string }) {
  const [image, setImage] = useState<{ blob: Blob; url: string }>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const url = URL.createObjectURL(frame.jpeg);
    setImage({ blob: frame.jpeg, url });
    setFailed(false);
    return () => URL.revokeObjectURL(url);
  }, [frame.jpeg]);
  if (failed) return <p role="status">The image could not be displayed.</p>;
  if (!image || image.blob !== frame.jpeg) return <p role="status">Preparing image…</p>;
  return <img key={image.url} className="camera-feed-image" src={image.url} alt={description} onError={() => setFailed(true)}/>;
}

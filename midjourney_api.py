"""Python client for Midjourney image, edit and video workflows on MuAPI."""

import os
import time
from typing import Any, Dict, List, Optional

import requests


DEFAULT_BASE_URL = "https://api.muapi.ai/api/v1"
MODEL_ENDPOINTS = {
    "midjourney-v7": "midjourney-v7",
    "midjourney-v8": "midjourney-v8",
    "midjourney-niji": "midjourney-niji",
    "midjourney-v8-niji": "midjourney-v8-niji",
}
IMAGINE_VERSIONS = frozenset({"8.2", "8.1", "7", "6.1", "5.2", "5.1", "niji 8", "niji 7", "niji 6"})
SUPPORTED_ASPECT_RATIOS = frozenset({"1:1", "16:9", "9:16", "3:4", "4:3", "21:9"})
NIJI_V8_ASPECT_RATIOS = SUPPORTED_ASPECT_RATIOS | {"3:2", "2:3", "4:5", "5:4"}
TERMINAL_SUCCESS_STATUSES = frozenset({"completed", "success", "succeeded", "done"})
TERMINAL_FAILURE_STATUSES = frozenset({"failed", "error", "cancelled", "canceled"})


class MidjourneyAPI:
    """Submit Midjourney jobs (generate, imagine, follow-ups, edit, video) and retrieve their results."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        session: Optional[requests.Session] = None,
    ):
        self.api_key = api_key or os.getenv("MUAPI_API_KEY")
        if not self.api_key:
            raise ValueError("An API key is required. Set MUAPI_API_KEY or pass api_key.")

        configured_base_url = base_url or os.getenv("MIDJOURNEY_API_BASE_URL") or DEFAULT_BASE_URL
        self.base_url = configured_base_url.rstrip("/")
        self.headers = {"x-api-key": self.api_key, "Content-Type": "application/json"}
        self.session = session or requests.Session()

    def generate(
        self,
        prompt: str,
        *,
        model: str = "midjourney-v8",
        image_url: Optional[str] = None,
        aspect_ratio: str = "1:1",
        stylize: int = 100,
        chaos: int = 0,
        weird: int = 0,
        negative_prompt: Optional[str] = None,
        seed: Optional[int] = None,
        webhook_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generate four images with Midjourney V7, V8, or Niji."""
        self._validate_generation(
            prompt,
            model=model,
            aspect_ratio=aspect_ratio,
            stylize=stylize,
            chaos=chaos,
            weird=weird,
            seed=seed,
        )
        payload = self._without_none(
            {
                "prompt": prompt,
                "image_url": image_url,
                "aspect_ratio": aspect_ratio,
                "stylize": stylize,
                "chaos": chaos,
                "weird": weird,
                "negative_prompt": negative_prompt,
                "seed": seed,
                "webhook_url": webhook_url,
            }
        )
        return self._post(MODEL_ENDPOINTS[model], payload)

    def v8(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
        """Generate four images with Midjourney V8."""
        return self.generate(prompt, model="midjourney-v8", **kwargs)

    def v7(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
        """Generate four images with Midjourney V7."""
        return self.generate(prompt, model="midjourney-v7", **kwargs)

    def niji(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
        """Generate four anime or illustration-style images with Midjourney Niji."""
        return self.generate(prompt, model="midjourney-niji", **kwargs)

    def v8_niji(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
        """Generate four anime or illustration images with Midjourney Niji V8 (supports ``style="raw"``)."""
        style = kwargs.pop("style", None)
        if style is not None and style != "raw":
            raise ValueError('style must be "raw" when provided.')
        task_kwargs = dict(kwargs)
        payload_extra = {"style": style} if style else None
        return self._generate(prompt, "midjourney-v8-niji", extra=payload_extra, **task_kwargs)

    def imagine(self, prompt: str, *, version: str = "8.2", aspect_ratio: str = "1:1", speed: str = "fast", **options: Any) -> Dict[str, Any]:
        """Full-control Midjourney generation (``midjourney-imagine``).

        ``version`` is one of 8.2, 8.1, 7, 6.1, 5.2, 5.1, "niji 8", "niji 7", "niji 6". ``speed`` is
        relaxed, fast or turbo. Extra options: ``images_list``, ``iw``, ``stylize``, ``chaos``, ``weird``,
        ``seed``, ``negative_prompt``, ``raw``, ``tile``, ``draft`` (24 previews), ``hd`` (native 2K),
        ``quality``, ``sref``, ``sw``, ``dref``, ``dw``, ``stop``, ``exp`` and ``webhook_url``.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        if version not in IMAGINE_VERSIONS:
            raise ValueError(f"Unsupported version {version!r}. Choose one of: {', '.join(sorted(IMAGINE_VERSIONS))}.")
        payload = {"prompt": prompt, "version": version, "aspect_ratio": aspect_ratio, "speed": speed, **options}
        return self._post("midjourney-imagine", self._without_none(payload))

    # ── Follow-ups on a completed generation (same account, within 72 hours) ──
    def variation(self, request_id: str, index: int = 1, strength: str = "subtle", **kw: Any) -> Dict[str, Any]:
        """Four subtle or strong variations of one image (``strength``: subtle | strong)."""
        return self._followup("midjourney-variation", request_id, index, strength=strength, **kw)

    def upscale(self, request_id: str, index: int = 1, mode: str = "subtle", **kw: Any) -> Dict[str, Any]:
        """2x upscale of one image (``mode``: subtle | creative)."""
        return self._followup("midjourney-upscale", request_id, index, mode=mode, **kw)

    def reroll(self, request_id: str, **kw: Any) -> Dict[str, Any]:
        """Re-run a completed generation with the same prompt and settings."""
        return self._followup("midjourney-reroll", request_id, None, **kw)

    def zoom(self, request_id: str, index: int = 1, zoom_ratio: float = 2, **kw: Any) -> Dict[str, Any]:
        """Zoom out 1.5x or 2x around one image."""
        return self._followup("midjourney-zoom", request_id, index, zoom_ratio=zoom_ratio, **kw)

    def pan(self, request_id: str, direction: str, index: int = 1, **kw: Any) -> Dict[str, Any]:
        """Extend one image ``left``, ``right``, ``up`` or ``down``."""
        if direction not in {"left", "right", "up", "down"}:
            raise ValueError("direction must be left, right, up or down.")
        return self._followup("midjourney-pan", request_id, index, direction=direction, **kw)

    def remix(self, request_id: str, index: int = 1, strength: str = "subtle", **kw: Any) -> Dict[str, Any]:
        """Re-render one image of an 8.2, 8.1 or Niji 8 generation with subtle or strong remixing."""
        return self._followup("midjourney-remix", request_id, index, strength=strength, **kw)

    def inpaint(self, request_id: str, mask_url: str, index: int = 1, prompt: Optional[str] = None, **kw: Any) -> Dict[str, Any]:
        """Repaint the white area of ``mask_url`` on one image of a 1:1 standard-quality generation."""
        return self._followup("midjourney-inpaint", request_id, index, mask_url=mask_url, prompt=prompt, **kw)

    # ── Standalone tools ──
    def edit(self, prompt: str, images_list: List[str], **options: Any) -> Dict[str, Any]:
        """Edit or restyle 1-4 images with Midjourney 8.2, 8.1 or Niji 8."""
        if not 1 <= len(images_list) <= 4:
            raise ValueError("images_list must contain 1 to 4 image URLs.")
        return self._post("midjourney-edit", self._without_none({"prompt": prompt, "images_list": images_list, **options}))

    def blend(self, images_list: List[str], aspect_ratio: str = "1:1", **options: Any) -> Dict[str, Any]:
        """Blend 2-4 images into four new images (aspect ratio 1:1, 2:3 or 3:2)."""
        if not 2 <= len(images_list) <= 4:
            raise ValueError("images_list must contain 2 to 4 image URLs.")
        return self._post("midjourney-blend", self._without_none({"images_list": images_list, "aspect_ratio": aspect_ratio, **options}))

    def describe(self, image_url: str, **options: Any) -> Dict[str, Any]:
        """Return a text description of an image; read it from ``outputs[0]`` of the result."""
        return self._post("midjourney-describe", self._without_none({"image_url": image_url, **options}))

    def video(self, *, request_id: Optional[str] = None, index: int = 1, image_url: Optional[str] = None, **options: Any) -> Dict[str, Any]:
        """Animate a Midjourney result (``request_id`` + ``index``) or any first frame (``image_url``) into ~5s clips.

        Options: ``prompt``, ``end_image_url``, ``resolution`` (480p | 720p), ``motion`` (low | high), ``batch_size`` (1, 2 or 4).
        """
        if bool(request_id) == bool(image_url):
            raise ValueError("Provide exactly one of request_id or image_url.")
        payload = {"request_id": request_id, "index": index if request_id else None, "image_url": image_url, **options}
        return self._post("midjourney-video", self._without_none(payload))

    def text_to_image(self, prompt: str, **kwargs: Any) -> Dict[str, Any]:
        """Compatibility alias for :meth:`v8`, the default image workflow."""
        return self.v8(prompt, **kwargs)

    def get_result(self, request_id: str) -> Dict[str, Any]:
        """Retrieve the current status and output for a submitted job."""
        if not request_id:
            raise ValueError("request_id is required.")
        response = self.session.get(
            f"{self.base_url}/predictions/{request_id}/result",
            headers=self.headers,
            timeout=30,
        )
        response.raise_for_status()
        return response.json()

    def wait_for_completion(
        self,
        request_id: str,
        poll_interval: float = 5,
        timeout: float = 900,
    ) -> Dict[str, Any]:
        """Poll until a job completes, fails, or reaches the timeout."""
        if poll_interval < 0:
            raise ValueError("poll_interval must be zero or greater.")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.get_result(request_id)
            status = str(result.get("status", "")).lower()
            if status in TERMINAL_SUCCESS_STATUSES:
                return result
            if status in TERMINAL_FAILURE_STATUSES:
                detail = result.get("error") or result.get("message") or result
                raise RuntimeError(f"Midjourney generation {status}: {detail}")

            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(poll_interval, remaining))

        raise TimeoutError(f"Timed out waiting for Midjourney job {request_id}.")

    def generate_and_wait(
        self,
        prompt: str,
        *,
        poll_interval: float = 5,
        timeout: float = 900,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Submit a generation and block until the final result is available."""
        submission = self.generate(prompt, **kwargs)
        request_id = submission.get("request_id")
        if not request_id:
            raise RuntimeError(f"No request_id in submission response: {submission}")
        return self.wait_for_completion(request_id, poll_interval=poll_interval, timeout=timeout)

    @staticmethod
    def extract_image_urls(result: Dict[str, Any]) -> List[str]:
        """Extract generated image URLs from a completed MuAPI result."""
        outputs = result.get("outputs")
        if isinstance(outputs, list):
            return [str(item) for item in outputs if item]
        if isinstance(outputs, str) and outputs:
            return [outputs]

        output = result.get("output")
        if isinstance(output, dict):
            images = output.get("images") or output.get("image")
            if isinstance(images, list):
                return [str(item) for item in images if item]
            if isinstance(images, str) and images:
                return [images]
        if isinstance(output, list):
            return [str(item) for item in output if item]
        if isinstance(output, str) and output:
            return [output]
        return []

    def _generate(self, prompt: str, model: str, *, extra: Optional[Dict[str, Any]] = None, **kwargs: Any) -> Dict[str, Any]:
        params = {"image_url": None, "aspect_ratio": "1:1", "stylize": 100, "chaos": 0, "weird": 0,
                  "negative_prompt": None, "seed": None, "webhook_url": None}
        unknown = set(kwargs) - set(params)
        if unknown:
            raise TypeError(f"Unexpected arguments: {', '.join(sorted(unknown))}")
        params.update(kwargs)
        self._validate_generation(prompt, model=model, aspect_ratio=params["aspect_ratio"], stylize=params["stylize"],
                                  chaos=params["chaos"], weird=params["weird"], seed=params["seed"])
        payload = self._without_none({"prompt": prompt, **params, **(extra or {})})
        return self._post(MODEL_ENDPOINTS[model], payload)

    def _followup(self, endpoint: str, request_id: str, index: Optional[int], **fields: Any) -> Dict[str, Any]:
        if not request_id:
            raise ValueError("request_id of a completed Midjourney generation is required.")
        if index is not None and not 1 <= index <= 4:
            raise ValueError("index must be between 1 and 4.")
        payload = {"request_id": request_id, "index": index, **fields}
        return self._post(endpoint, self._without_none(payload))

    def _post(self, endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = self.session.post(
            f"{self.base_url}/{endpoint}",
            json=payload,
            headers=self.headers,
            timeout=120,
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _without_none(payload: Dict[str, Any]) -> Dict[str, Any]:
        return {key: value for key, value in payload.items() if value is not None}

    @staticmethod
    def _validate_generation(
        prompt: str,
        *,
        model: str,
        aspect_ratio: str,
        stylize: int,
        chaos: int,
        weird: int,
        seed: Optional[int],
    ) -> None:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string.")
        if model not in MODEL_ENDPOINTS:
            supported = ", ".join(MODEL_ENDPOINTS)
            raise ValueError(f"Unsupported model {model!r}. Choose one of: {supported}.")
        allowed_ratios = NIJI_V8_ASPECT_RATIOS if model == "midjourney-v8-niji" else SUPPORTED_ASPECT_RATIOS
        if aspect_ratio not in allowed_ratios:
            supported = ", ".join(sorted(allowed_ratios))
            raise ValueError(f"Unsupported aspect_ratio {aspect_ratio!r}. Choose one of: {supported}.")
        if not 0 <= stylize <= 1000:
            raise ValueError("stylize must be between 0 and 1000.")
        if not 0 <= chaos <= 100:
            raise ValueError("chaos must be between 0 and 100.")
        if not 0 <= weird <= 3000:
            raise ValueError("weird must be between 0 and 3000.")
        if seed is not None and not 0 <= seed <= 4294967295:
            raise ValueError("seed must be between 0 and 4294967295.")

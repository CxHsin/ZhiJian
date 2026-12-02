import { useEffect, useRef, useState, type ChangeEvent, type CSSProperties } from "react";

const defaultTitle = "知笺 · Wayfinder";
const defaultBrand = "知笺";
const imageTypes = ["image/png", "image/jpeg", "image/webp"];
const imageLimit = 512 * 1024;
const brandLimit = 40;

const themes = { dark: "深色", light: "浅色", system: "跟随系统" };
const uiFonts = {
  default: { label: "默认界面字体", family: "var(--default-ui-font)" },
  system: { label: "系统无衬线", family: 'system-ui, "Microsoft YaHei", sans-serif' },
  chinese: { label: "中文黑体优先", family: '"Microsoft YaHei", "PingFang SC", system-ui, sans-serif' },
};
const readingFonts = {
  default: { label: "随界面字体", family: "var(--ui-font, var(--default-ui-font))" },
  serif: { label: "宋体 / 衬线", family: '"Songti SC", SimSun, Georgia, serif' },
  sans: { label: "黑体 / 无衬线", family: '"Microsoft YaHei", "PingFang SC", sans-serif' },
};
const codeFonts = {
  default: { label: "默认等宽字体", family: 'ui-monospace, Consolas, monospace' },
  courier: { label: "Courier New", family: '"Courier New", monospace' },
  consolas: { label: "Consolas", family: 'Consolas, "Liberation Mono", monospace' },
};

type Appearance = {
  brand: string;
  icon: string | null;
  theme: keyof typeof themes;
  uiFont: keyof typeof uiFonts;
  readingFont: keyof typeof readingFonts;
  codeFont: keyof typeof codeFonts;
};

const defaults: Appearance = {
  brand: "", icon: null, theme: "dark", uiFont: "default", readingFont: "default", codeFont: "default",
};

function storageKey(userId: string) {
  return `zhijian-appearance:${userId}`;
}

function storedOption<Key extends string>(value: unknown, options: Record<Key, unknown>, fallback: Key): Key {
  return typeof value === "string" && Object.hasOwn(options, value) ? value as Key : fallback;
}

function readAppearance(userId: string): Appearance {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(userId)) ?? "null");
    if (!saved) return defaults;
    return {
      brand: typeof saved.brand === "string" ? saved.brand.slice(0, brandLimit) : defaults.brand,
      icon: typeof saved.icon === "string" && /^data:image\/(png|jpeg|webp);base64,/.test(saved.icon) ? saved.icon : null,
      theme: storedOption(saved.theme, themes, defaults.theme),
      uiFont: storedOption(saved.uiFont, uiFonts, defaults.uiFont),
      readingFont: storedOption(saved.readingFont, readingFonts, defaults.readingFont),
      codeFont: storedOption(saved.codeFont, codeFonts, defaults.codeFont),
    };
  } catch {
    return defaults;
  }
}

function fontVariables(appearance: Appearance) {
  return {
    "--ui-font": uiFonts[appearance.uiFont].family,
    "--reading-font": readingFonts[appearance.readingFont].family,
    "--code-font": codeFonts[appearance.codeFont].family,
  };
}

export function useAppearance(userId: string | undefined) {
  const [saved, setSaved] = useState<{ userId: string; value: Appearance } | null>(null);
  const appearance = !userId ? defaults : saved?.userId === userId ? saved.value : readAppearance(userId);
  const brand = appearance.brand || defaultBrand;

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = appearance.theme;
    for (const [name, value] of Object.entries(fontVariables(appearance))) root.style.setProperty(name, value);
    document.title = `${brand} · Wayfinder`;
    if (!appearance.icon) return;

    const favicon = document.createElement("link");
    favicon.rel = "icon";
    favicon.href = appearance.icon;
    document.head.append(favicon);
    return () => favicon.remove();
  }, [appearance.theme, appearance.icon, appearance.uiFont, appearance.readingFont, appearance.codeFont, brand]);

  function saveAppearance(value: Appearance) {
    if (!userId) return;
    if (value === defaults) localStorage.removeItem(storageKey(userId));
    else localStorage.setItem(storageKey(userId), JSON.stringify(value));
    setSaved({ userId, value });
  }

  return { appearance, brand, saveAppearance };
}

export function BrandMark({ icon }: { icon: string | null }) {
  return <div className="brand-mark" aria-hidden="true">{icon ? <img src={icon} alt="" /> : "知"}</div>;
}

type FontField = "uiFont" | "readingFont" | "codeFont";
const fontFields = [
  { id: "uiFont", label: "界面字体", options: uiFonts },
  { id: "readingFont", label: "阅读字体", options: readingFonts },
  { id: "codeFont", label: "代码字体", options: codeFonts },
] satisfies Array<{ id: FontField; label: string; options: Record<string, { label: string }> }>;

export function AppearanceSettings({ appearance, onSave }: { appearance: Appearance; onSave: (value: Appearance) => void }) {
  const [draft, setDraft] = useState(appearance);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [readingImage, setReadingImage] = useState(false);
  const iconInput = useRef<HTMLInputElement>(null);
  const previewBrand = draft.brand.trim() || defaultBrand;

  function update<Key extends keyof Appearance>(key: Key, value: Appearance[Key]) {
    setDraft(current => ({ ...current, [key]: value }));
    setError("");
    setStatus("");
  }

  function save(value: Appearance, message: string) {
    try {
      onSave(value);
      setDraft(value);
      setError("");
      setStatus(message);
    } catch {
      setStatus("");
      setError("无法写入浏览器存储。请检查本站的存储权限或可用空间。");
    }
  }

  function uploadIcon(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setStatus("");
    if (!imageTypes.includes(file.type) || file.size > imageLimit) {
      setError("请选择不超过 512 KB 的 PNG、JPEG 或 WebP 图片。");
      return;
    }

    setReadingImage(true);
    setError("");
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result);
      const image = new Image();
      image.src = dataUrl;
      void image.decode().then(
        () => update("icon", dataUrl),
        () => setError("无法打开这张图片，请选择另一张。"),
      ).finally(() => setReadingImage(false));
    };
    reader.onerror = () => {
      setError("读取图片失败，请重新选择。");
      setReadingImage(false);
    };
    reader.readAsDataURL(file);
  }

  return (
    <form className="appearance-form" onSubmit={event => {
      event.preventDefault();
      save({ ...draft, brand: draft.brand.trim() }, "外观已保存");
    }}>
      <section aria-labelledby="appearance-brand">
        <h3 id="appearance-brand">品牌</h3>
        <div className="settings-group">
          <label className="settings-row">
            <span>工作区名称<small>显示在侧栏和浏览器标签页，留空使用「知笺」。</small></span>
            <input value={draft.brand} maxLength={brandLimit} placeholder={defaultBrand} onChange={event => update("brand", event.target.value)} />
          </label>
          <div className="settings-row">
            <span>工作区图标<small id="appearance-icon-hint">PNG、JPEG 或 WebP，最大 512 KB。</small></span>
            <div className="appearance-icon-actions">
              <input ref={iconInput} id="appearance-icon" type="file" accept={imageTypes.join(",")} hidden onChange={uploadIcon} />
              <button type="button" className="secondary" disabled={readingImage} aria-describedby="appearance-icon-hint" onClick={() => iconInput.current?.click()}>
                {readingImage ? "正在读取…" : draft.icon ? "更换图标" : "上传图标"}
              </button>
              {draft.icon && <button type="button" className="secondary" disabled={readingImage} onClick={() => update("icon", null)}>使用默认图标</button>}
            </div>
          </div>
          <div className="appearance-brand-preview">
            <span>预览</span><BrandMark icon={draft.icon} /><strong>{previewBrand}</strong><span className="appearance-tab-preview">{draft.brand.trim() ? `${previewBrand} · Wayfinder` : defaultTitle}</span>
          </div>
        </div>
      </section>
      <section aria-labelledby="appearance-style">
        <h3 id="appearance-style">主题与字体</h3>
        <div className="settings-group">
          <label className="settings-row">
            <span>主题</span>
            <select value={draft.theme} onChange={event => update("theme", storedOption(event.target.value, themes, defaults.theme))}>
              {Object.entries(themes).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          {fontFields.map(({ id, label, options }) => (
            <label className="settings-row" key={id}>
              <span>{label}</span>
              <select value={draft[id]} onChange={event => update(id, event.target.value as Appearance[FontField])}>
                {Object.entries(options).map(([value, option]) => <option key={value} value={value}>{option.label}</option>)}
              </select>
            </label>
          ))}
          <div className="appearance-font-preview" data-theme={draft.theme} style={fontVariables(draft) as CSSProperties}>
            <span>界面</span><strong>设置与导航 · Settings</strong>
            <span>阅读</span><span className="appearance-reading-sample">把零散想法写成一页笔记。</span>
            <span>代码</span><code>const answer = 42;</code>
          </div>
        </div>
      </section>
      <div className="actions appearance-save">
        <button type="submit" disabled={readingImage}>保存外观</button>
        <button type="button" className="secondary" disabled={readingImage} onClick={() => save(defaults, "已恢复默认外观")}>恢复默认</button>
        {status && <span role="status">{status}</span>}
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  );
}

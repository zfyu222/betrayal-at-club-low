using System.Collections.Generic;
using TMPro;
using UnityEngine;

namespace ClubLowLocalization
{
    public static class ChineseFonts
    {
        private const string ResourceKey = "club-low-localization/chinese";
        private static Font systemFont;
        private static TMP_FontAsset fallback;
        private static List<TMP_FontAsset> replacement;
        private static bool initializing;

        private static Font SystemFont()
        {
            if (systemFont == null)
            {
                systemFont = Resources.Load<Font>(ResourceKey);
                if (systemFont != null)
                    systemFont.hideFlags = HideFlags.HideAndDontSave;
            }
            return systemFont;
        }

        public static List<TMP_FontAsset> AddFallback(List<TMP_FontAsset> existing)
        {
            if (initializing)
                return existing;
            if (fallback == null)
            {
                initializing = true;
                try
                {
                    Font font = SystemFont();
                    if (font != null)
                    {
                        fallback = TMP_FontAsset.CreateFontAsset(font);
                        if (fallback != null)
                        {
                            fallback.name = "Club Low Chinese Fallback";
                            fallback.hideFlags = HideFlags.HideAndDontSave;
                            if (fallback.TryAddCharacters("新游戏设置统计退出", out string missing))
                                Debug.Log("[ClubLowLocalization] Embedded Chinese font loaded and menu glyphs verified.");
                            else
                                Debug.LogWarning("[ClubLowLocalization] Missing Chinese glyphs: " + missing);
                        }
                    }
                }
                finally
                {
                    initializing = false;
                }
            }
            if (fallback == null)
                return existing;
            if (existing == null)
                return replacement ?? (replacement = new List<TMP_FontAsset> { fallback });
            if (!existing.Contains(fallback))
            {
                int terminator = existing.IndexOf(null);
                existing.Insert(terminator < 0 ? existing.Count : terminator, fallback);
            }
            return existing;
        }

        public static Font FontForText(string text, Font existing)
        {
            if (string.IsNullOrEmpty(text))
                return existing;
            foreach (char c in text)
            {
                if ((c >= '\u3400' && c <= '\u9fff') || (c >= '\u3000' && c <= '\u303f'))
                    return SystemFont() ?? existing;
            }
            return existing;
        }
    }
}

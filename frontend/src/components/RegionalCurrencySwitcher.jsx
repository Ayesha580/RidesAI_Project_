export const REGION_CHOICES = [
  { country: "US", label: "USA — $", symbol: "$", code: "USD", badge: "USA" },
  { country: "GB", label: "UK — £", symbol: "£", code: "GBP", badge: "UK" },
  { country: "PK", label: "Pakistan — Rs.", symbol: "Rs.", code: "PKR", badge: "Pakistan" },
];

export const DEFAULT_FX = {
  US: { symbol: "$", code: "USD", fx_rate: 1.0, decimals: 2 },
  GB: { symbol: "£", code: "GBP", fx_rate: 0.79, decimals: 2 },
  PK: { symbol: "Rs.", code: "PKR", fx_rate: 278.0, decimals: 0 },
};

export const USD_BILLING_NOTE =
  "Prices shown in your local currency for convenience. All subscriptions are billed in USD ($).";

export function formatConvertedLocalPrice(usdAmount, countryCode = "US", pricingConfig = null) {
  const num = Number(usdAmount);
  if (usdAmount === null || usdAmount === undefined || usdAmount === "" || Number.isNaN(num)) {
    return "-";
  }
  const code = String(countryCode || "US").toUpperCase();
  const cfgFx =
    pricingConfig?.country === code && pricingConfig?.display_currency
      ? pricingConfig.display_currency
      : DEFAULT_FX[code] || DEFAULT_FX.US;

  const rate = Number(cfgFx.fx_rate || 1);
  const decimals = cfgFx.decimals != null ? Number(cfgFx.decimals) : code === "PK" ? 0 : 2;
  const converted = num * rate;
  const symbol = cfgFx.symbol || "$";

  const formattedNum = converted.toLocaleString(code === "PK" ? "en-PK" : "en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  return symbol.endsWith(".") ? `${symbol} ${formattedNum}` : `${symbol}${formattedNum}`;
}

export default function RegionalCurrencySwitcher({ country, onChange, compact = false }) {
  const current = String(country || "US").toUpperCase();
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: compact ? 4 : 6,
        padding: compact ? 4 : 5,
        borderRadius: 999,
        background: "#fff",
        border: "1px solid #f0e8f1",
        boxShadow: "0 4px 12px rgba(41, 35, 49, 0.04)",
        flexWrap: "wrap",
      }}
      role="group"
      aria-label="Select region and display currency"
    >
      {REGION_CHOICES.map((opt) => {
        const active = current === opt.country;
        return (
          <button
            key={opt.country}
            type="button"
            onClick={() => onChange?.(opt.country)}
            style={{
              padding: compact ? "5px 10px" : "7px 14px",
              borderRadius: 999,
              border: 0,
              cursor: "pointer",
              fontSize: compact ? 12 : 13,
              fontWeight: 700,
              background: active
                ? "linear-gradient(120deg, #ff77ff 0%, #ed55ed 55%, #a94acb 100%)"
                : "transparent",
              color: active ? "#fff" : "#625b69",
              transition: "all .16s ease",
            }}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

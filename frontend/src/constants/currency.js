export const CURRENCY_BY_COUNTRY = {
  GB: { code: "GBP", symbol: "£", decimals: 2, locale: "en-GB" },
  US: { code: "USD", symbol: "$", decimals: 2, locale: "en-US" },
  PK: { code: "PKR", symbol: "Rs. ", decimals: 0, locale: "en-PK" },
};

export function getCurrencyConfig(country) {
  const code = String(country || "US").trim().toUpperCase();
  return CURRENCY_BY_COUNTRY[code] || CURRENCY_BY_COUNTRY.US;
}

export function getCurrencySymbol(country) {
  return getCurrencyConfig(country).symbol;
}

export function getCurrencyLabel(country) {
  return getCurrencyConfig(country).symbol.trim();
}

export function formatCompanyMoney(amount, country, options = {}) {
  const cfg = getCurrencyConfig(country);
  const num = Number(amount || 0);
  const minimumFractionDigits =
    options.minimumFractionDigits !== undefined
      ? options.minimumFractionDigits
      : cfg.decimals;
  const maximumFractionDigits =
    options.maximumFractionDigits !== undefined
      ? options.maximumFractionDigits
      : cfg.decimals;
  const formatted = num.toLocaleString(cfg.locale, {
    minimumFractionDigits,
    maximumFractionDigits,
  });
  return `${cfg.symbol}${formatted}`;
}

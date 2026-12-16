// Giao diện của bộ slide độc lập theo theme đã tính ở máy chủ (theme + brand kit): biến CSS và trang trí (chân slide, logo)
import { createContext } from 'react'
import { themeStyle } from './theme'

export const deckStyle = (theme) => ({ ...themeStyle({ accent: theme.accent, font: theme.font }), '--slide-bg': theme.bg })
export const deckDeco = (theme) => ({ footer: theme.footer, logo: theme.logo })

// Trang trí của bộ slide độc lập: chữ chân slide, logo góc trên phải. Không có (slide trong khóa) thì như cũ
export const SlideDeco = createContext(null)

import type { ButtonHTMLAttributes } from 'react'
import { buttonClass, type Size, type Variant } from './buttonClass'

export function Button({ variant = 'secondary', size = 'md', className = '', ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant, size?: Size }) {
  return <button className={`${buttonClass(variant, size)} ${className}`} {...rest} />
}

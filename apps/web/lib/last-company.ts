export function lastCompanyCookieName(userId: string): string {
  return `didban_last_company_${userId}`;
}

export function startPageCookieName(userId: string, companyId: string) {
  return `didban_start_${userId}_${companyId}`;
}

export function rememberCompany(userId: string, companyId: string): void {
  const secure = window.location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = `${lastCompanyCookieName(userId)}=${companyId}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
}

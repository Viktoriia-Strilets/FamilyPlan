import { API_URLS, getHeaders, handleResponse } from './http';
const API_URL = API_URLS.shopping;

export async function getShoppingItems() {
  return handleResponse(await fetch(`${API_URL}/items`, { headers: getHeaders(false) }));
}

export async function createShoppingItem(data) {
  return handleResponse(await fetch(`${API_URL}/items`, {
    method: 'POST', headers: getHeaders(), body: JSON.stringify(data),
  }));
}

export async function updateShoppingItem(id, data) {
  return handleResponse(await fetch(`${API_URL}/items/${id}`, {
    method: 'PUT', headers: getHeaders(), body: JSON.stringify(data),
  }));
}

export async function markItemAsPurchased(id, actualPrice, purchaseDate) {
  const price = Number(actualPrice);

  if (
    actualPrice === '' ||
    actualPrice == null ||
    !Number.isFinite(price) ||
    price <= 0
  ) {
    throw new Error(
      'Вкажіть фактичну суму покупки, більшу за нуль.'
    );
  }

  if (!purchaseDate) {
    throw new Error('Вкажіть фактичну дату покупки.');
  }

  return handleResponse(
    await fetch(`${API_URL}/items/${id}/buy`, {
      method: 'PATCH',
      headers: getHeaders(),
      body: JSON.stringify({
        actual_price: price,
        purchase_date: `${purchaseDate}T12:00:00`,
      }),
    })
  );
}

export async function deleteShoppingItem(id) {
  return handleResponse(await fetch(`${API_URL}/items/${id}`, {
    method: 'DELETE', headers: getHeaders(false),
  }));
}

export async function getPurchaseHistory() {
  return handleResponse(await fetch(`${API_URL}/history`, { headers: getHeaders(false) }));
}

export async function getShoppingRecommendations() {
  return handleResponse(await fetch(`${API_URL}/recommendations`, { headers: getHeaders(false) }));
}

export async function getShoppingReminders() {
  return handleResponse(await fetch(`${API_URL}/reminders`, { headers: getHeaders(false) }));
}
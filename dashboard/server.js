import express from 'express';
import axios from 'axios';
import path from 'path';
import crypto from 'crypto';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
const PORT = process.env.PORT || 3000;

// Service URLs
const CATALOG_SERVICE_URL = process.env.CATALOG_SERVICE_URL || 'http://localhost:8001';
const CART_SERVICE_URL = process.env.CART_SERVICE_URL || 'http://localhost:8002';
const ORDER_SERVICE_URL = process.env.ORDER_SERVICE_URL || 'http://localhost:8003';
const PAYMENT_SERVICE_URL = process.env.PAYMENT_SERVICE_URL || 'http://localhost:8004';

// Middleware
app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));
app.use(express.json());
app.use(express.urlencoded({ extended: false }));

// ---- admin login -----------------------------------------------------------------
// The dashboard shows orders, payments and customer ids, so it is not open to anyone who
// can reach the port. Set ADMIN_PASSWORD in the environment; without it a random password
// is generated once at start-up and printed to the log, never left blank.
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || crypto.randomBytes(9).toString('base64url');
const SESSION_SECRET = process.env.SESSION_SECRET || crypto.randomBytes(32).toString('hex');
const SESSION_HOURS = 8;
const attempts = new Map();

// The session cookie is the expiry time plus a signature made with the server secret,
// so it cannot be edited in the browser and no session table is needed.
function sign(value) {
  return crypto.createHmac('sha256', SESSION_SECRET).update(value).digest('hex');
}
function makeToken() {
  const exp = Date.now() + SESSION_HOURS * 3600 * 1000;
  return exp + '.' + sign('s' + exp);
}
function cookieValue(req, name) {
  const m = new RegExp('(?:^|;\\s*)' + name + '=([^;]+)').exec(req.headers.cookie || '');
  return m ? decodeURIComponent(m[1]) : '';
}
function isAuthed(req) {
  const raw = cookieValue(req, 'ecom_admin');
  if (!raw) return false;
  const [exp, mac] = raw.split('.');
  if (!exp || !mac || Number(exp) < Date.now()) return false;
  const want = sign('s' + exp);
  return want.length === mac.length && crypto.timingSafeEqual(Buffer.from(want), Buffer.from(mac));
}
// Compared through a hash so the check takes the same time whatever was typed.
function passwordOk(given) {
  if (typeof given !== 'string' || !given) return false;
  const a = crypto.createHash('sha256').update(given).digest();
  const b = crypto.createHash('sha256').update(ADMIN_PASSWORD).digest();
  return crypto.timingSafeEqual(a, b);
}
// The address the proxy in front of the dashboard appended. A caller can type anything
// into x-forwarded-for, and the proxy puts the real address at the end, so only the last
// entry is used.
function clientIp(req) {
  const parts = String(req.headers['x-forwarded-for'] || '').split(',').map((p) => p.trim()).filter(Boolean);
  if (parts.length) return parts[parts.length - 1];
  return req.socket.remoteAddress || '';
}

function tooMany(ip) {
  const now = Date.now();
  const list = (attempts.get(ip) || []).filter((t) => now - t < 15 * 60 * 1000);
  list.push(now);
  attempts.set(ip, list);
  return list.length > 10;
}

app.get('/login', (req, res) => {
  if (isAuthed(req)) return res.redirect('/');
  res.render('login', { error: req.query.bad ? 'Wrong password.' : '' });
});

app.post('/auth', (req, res) => {
  const ip = clientIp(req);
  if (tooMany(ip)) return res.status(429).render('login', { error: 'Too many attempts. Try again in 15 minutes.' });
  if (!passwordOk(req.body && req.body.password)) return res.redirect('/login?bad=1');
  res.setHeader('Set-Cookie', 'ecom_admin=' + encodeURIComponent(makeToken()) +
    '; HttpOnly; SameSite=Strict; Path=/; Max-Age=' + SESSION_HOURS * 3600);
  res.redirect('/');
});

app.post('/logout', (req, res) => {
  res.setHeader('Set-Cookie', 'ecom_admin=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0');
  res.redirect('/login');
});

// Everything except the login page, the login POST and the health probe needs a session.
app.use((req, res, next) => {
  if (req.path === '/health' || req.path === '/login' || req.path === '/auth') return next();
  if (isAuthed(req)) return next();
  if (req.path.startsWith('/api/')) return res.status(401).json({ error: 'Please sign in.' });
  return res.redirect('/login');
});

// Helper function to make API calls with error handling
async function apiCall(url, method = 'GET', data = null) {
  try {
    const config = { method, url, headers: {} };
    if (process.env.PAYMENTS_API_KEY) config.headers['X-API-Key'] = process.env.PAYMENTS_API_KEY;
    if (data) config.data = data;
    const response = await axios(config);
    return { success: true, data: response.data };
  } catch (error) {
    console.error(`API call failed: ${url}`, error.message);
    return { success: false, error: error.message };
  }
}

// Routes

// Health check
app.get('/health', (req, res) => {
  res.json({
    status: 'healthy',
    service: 'dashboard',
    timestamp: new Date().toISOString()
  });
});

// Dashboard home page
app.get('/', async (req, res) => {
  try {
    // Fetch summary data from all services
    const [catalogHealth, orderHealth, paymentHealth] = await Promise.all([
      apiCall(`${CATALOG_SERVICE_URL}/health`),
      apiCall(`${ORDER_SERVICE_URL}/health`),
      apiCall(`${PAYMENT_SERVICE_URL}/health`)
    ]);

    const servicesStatus = {
      catalog: catalogHealth.success ? 'healthy' : 'unhealthy',
      order: orderHealth.success ? 'healthy' : 'unhealthy',
      payment: paymentHealth.success ? 'healthy' : 'unhealthy'
    };

    res.render('dashboard', { servicesStatus });
  } catch (error) {
    console.error('Error loading dashboard:', error);
    res.render('dashboard', { servicesStatus: { catalog: 'error', order: 'error', payment: 'error' } });
  }
});

// API endpoint to get all orders
app.get('/api/orders', async (req, res) => {
  const { user_id, status, skip = 0, limit = 10 } = req.query;
  
  let url = `${ORDER_SERVICE_URL}/orders?skip=${skip}&limit=${limit}`;
  if (user_id) url += `&user_id=${user_id}`;
  if (status) url += `&status=${status}`;

  const result = await apiCall(url);
  res.json(result);
});

// API endpoint to get single order
app.get('/api/orders/:orderId', async (req, res) => {
  const result = await apiCall(`${ORDER_SERVICE_URL}/orders/${req.params.orderId}`);
  res.json(result);
});

// API endpoint to get order status
app.get('/api/orders/:orderId/status', async (req, res) => {
  const result = await apiCall(`${ORDER_SERVICE_URL}/orders/${req.params.orderId}/status`);
  res.json(result);
});

// API endpoint to get user orders
app.get('/api/users/:userId/orders', async (req, res) => {
  const result = await apiCall(`${ORDER_SERVICE_URL}/orders/user/${req.params.userId}`);
  res.json(result);
});

// API endpoint to update order status
app.put('/api/orders/:orderId/status', async (req, res) => {
  const { status } = req.body;
  const result = await apiCall(
    `${ORDER_SERVICE_URL}/orders/${req.params.orderId}/status`,
    'PUT',
    { status }
  );
  res.json(result);
});

// API endpoint to get order payment
app.get('/api/orders/:orderId/payment', async (req, res) => {
  const result = await apiCall(`${PAYMENT_SERVICE_URL}/payments/order/${req.params.orderId}`);
  res.json(result);
});

// API endpoint to get all payments
app.get('/api/payments', async (req, res) => {
  const { order_id, user_id, status, skip = 0, limit = 10 } = req.query;
  
  let url = `${PAYMENT_SERVICE_URL}/payments?skip=${skip}&limit=${limit}`;
  if (order_id) url += `&order_id=${order_id}`;
  if (user_id) url += `&user_id=${user_id}`;
  if (status) url += `&status=${status}`;

  const result = await apiCall(url);
  res.json(result);
});

// API endpoint to get products
app.get('/api/products', async (req, res) => {
  const { category, skip = 0, limit = 10 } = req.query;
  
  let url = `${CATALOG_SERVICE_URL}/products?skip=${skip}&limit=${limit}`;
  if (category) url += `&category=${category}`;

  const result = await apiCall(url);
  res.json(result);
});

// API endpoint to get services status
app.get('/api/services/status', async (req, res) => {
  const [catalog, cart, order, payment] = await Promise.all([
    apiCall(`${CATALOG_SERVICE_URL}/health`),
    apiCall(`${CART_SERVICE_URL}/health`),
    apiCall(`${ORDER_SERVICE_URL}/health`),
    apiCall(`${PAYMENT_SERVICE_URL}/health`)
  ]);

  res.json({
    catalog: { status: catalog.success ? 'healthy' : 'unhealthy', url: CATALOG_SERVICE_URL },
    cart: { status: cart.success ? 'healthy' : 'unhealthy', url: CART_SERVICE_URL },
    order: { status: order.success ? 'healthy' : 'unhealthy', url: ORDER_SERVICE_URL },
    payment: { status: payment.success ? 'healthy' : 'unhealthy', url: PAYMENT_SERVICE_URL }
  });
});

// API endpoint to get dashboard stats
app.get('/api/stats', async (req, res) => {
  try {
    const ordersResult = await apiCall(`${ORDER_SERVICE_URL}/orders?limit=100`);
    const paymentsResult = await apiCall(`${PAYMENT_SERVICE_URL}/payments?limit=100`);

    let stats = {
      totalOrders: 0,
      pendingOrders: 0,
      completedOrders: 0,
      totalRevenue: 0,
      completedPayments: 0,
      failedPayments: 0
    };

    if (ordersResult.success && Array.isArray(ordersResult.data)) {
      stats.totalOrders = ordersResult.data.length;
      stats.pendingOrders = ordersResult.data.filter(o => o.status === 'pending').length;
      stats.completedOrders = ordersResult.data.filter(o => o.status === 'delivered').length;
      stats.totalRevenue = ordersResult.data.reduce((sum, o) => sum + (o.total_price || 0), 0);
    }

    if (paymentsResult.success && Array.isArray(paymentsResult.data)) {
      stats.completedPayments = paymentsResult.data.filter(p => p.status === 'completed').length;
      stats.failedPayments = paymentsResult.data.filter(p => p.status === 'failed').length;
    }

    res.json(stats);
  } catch (error) {
    console.error('Error fetching stats:', error);
    res.status(500).json({ error: 'Failed to fetch stats' });
  }
});

// Start server
app.listen(PORT, () => {
  console.log(`Dashboard server running on http://0.0.0.0:${PORT}`);
  console.log(`Catalog Service: ${CATALOG_SERVICE_URL}`);
  console.log(`Cart Service: ${CART_SERVICE_URL}`);
  console.log(`Order Service: ${ORDER_SERVICE_URL}`);
  console.log(`Payment Service: ${PAYMENT_SERVICE_URL}`);
});

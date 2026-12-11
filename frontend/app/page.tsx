'use client';

import { useEffect, useState } from 'react';
import axios from 'axios';

interface Customer {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
  total_spent: number;
  orders_count: number;
  created_at: string;
}

interface AbandonedCart {
  id: number;
  customer_id: number;
  checkout_url: string;
  cart_total: number;
  currency: string;
  abandoned_at: string;
  recovered: boolean;
}

export default function Dashboard() {
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [carts, setCarts] = useState<AbandonedCart[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchData();
  }, []);

  const fetchData = async () => {
    try {
      const [customersRes, cartsRes] = await Promise.all([
        axios.get('http://localhost:8000/api/customers'),
        axios.get('http://localhost:8000/api/abandoned-carts')
      ]);
      
      setCustomers(customersRes.data);
      setCarts(cartsRes.data);
      setLoading(false);
    } catch (error) {
      console.error('Error fetching data:', error);
      setLoading(false);
    }
  };

  const totalRevenueLost = carts.reduce((sum, cart) => sum + cart.cart_total, 0);
  const recoveryRate = carts.length > 0 
    ? ((carts.filter(c => c.recovered).length / carts.length) * 100).toFixed(1)
    : 0;

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="text-2xl text-gray-600">Loading...</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50 p-8">
      {/* Header */}
      <div className="mb-8">
        <h1 className="text-4xl font-bold text-gray-900">Automation SaaS Dashboard</h1>
        <p className="text-gray-600 mt-2">Abandoned Cart Recovery for Angel Boutique</p>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
        <div className="bg-white p-6 rounded-lg shadow-md">
          <h3 className="text-gray-500 text-sm font-medium">Total Customers</h3>
          <p className="text-4xl font-bold text-gray-900 mt-2">{customers.length}</p>
        </div>
        
        <div className="bg-white p-6 rounded-lg shadow-md">
          <h3 className="text-gray-500 text-sm font-medium">Abandoned Carts</h3>
          <p className="text-4xl font-bold text-orange-600 mt-2">{carts.length}</p>
        </div>
        
        <div className="bg-white p-6 rounded-lg shadow-md">
          <h3 className="text-gray-500 text-sm font-medium">Revenue at Risk</h3>
          <p className="text-4xl font-bold text-red-600 mt-2">
            ${totalRevenueLost.toFixed(2)}
          </p>
        </div>
        
        <div className="bg-white p-6 rounded-lg shadow-md">
          <h3 className="text-gray-500 text-sm font-medium">Recovery Rate</h3>
          <p className="text-4xl font-bold text-green-600 mt-2">{recoveryRate}%</p>
        </div>
      </div>

      {/* Abandoned Carts Table */}
      <div className="bg-white rounded-lg shadow-md mb-8">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-2xl font-bold text-gray-900">Recent Abandoned Carts</h2>
        </div>
        
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">ID</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Customer</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Cart Total</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Abandoned At</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {carts.map((cart) => {
                const customer = customers.find(c => c.id === cart.customer_id);
                return (
                  <tr key={cart.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm text-gray-900">{cart.id}</td>
                    <td className="px-6 py-4 text-sm text-gray-900">
                      {customer?.email || 'Unknown'}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-900">
                      ${cart.cart_total.toFixed(2)} {cart.currency}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {new Date(cart.abandoned_at).toISOString().slice(0, 16).replace('T', ' ')}
                    </td>
                    <td className="px-6 py-4">
                      <span className={`px-2 py-1 text-xs rounded-full ${
                        cart.recovered 
                          ? 'bg-green-100 text-green-800' 
                          : 'bg-yellow-100 text-yellow-800'
                      }`}>
                        {cart.recovered ? 'Recovered' : 'Pending'}
                      </span>
                    </td>
                    <td className="px-6 py-4">
                      <a 
                        href={cart.checkout_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-blue-600 hover:text-blue-800 text-sm font-medium"
                      >
                        View Cart →
                      </a>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          
          {carts.length === 0 && (
            <div className="text-center py-12 text-gray-500">
              No abandoned carts yet. Create a test cart to see it here!
            </div>
          )}
        </div>
      </div>

      {/* Customers Table */}
      <div className="bg-white rounded-lg shadow-md">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-2xl font-bold text-gray-900">Customers</h2>
        </div>
        
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Name</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Email</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Phone</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Orders</th>
                <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Total Spent</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {customers.map((customer) => (
                <tr key={customer.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm text-gray-900">
                    {customer.first_name} {customer.last_name}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-600">
                    {customer.email}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-600">
                    {customer.phone || 'N/A'}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-900">
                    {customer.orders_count}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-900">
                    ${customer.total_spent.toFixed(2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Refresh Button */}
      <div className="mt-8 text-center">
        <button
          onClick={fetchData}
          className="bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 px-6 rounded-lg shadow-md transition"
        >
          Refresh Data
        </button>
      </div>
    </div>
  );
}
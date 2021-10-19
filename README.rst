==========
Squeak API
==========

Setup for Test Database
=======================


Our tests expect a specific database setup.
The setup can be done with the following steps:

If not already present, the :code:`postgresql` repository needs
to be installed for a working PostgreSQL server.

Enter the psql command line as :code:`postgres` user:

.. code::

    sudo -i -u postgres
    psql

The tests assume the current user for database login.
We need to create the local user and a test database in psql:

.. code::

    CREATE USER <local user> CREATEDB;
    CREATE DATABASE squeak_test;


License
=======

This program is free software; you can redistribute it and/or
modify it under the terms of the GNU General Public License
as published by the Free Software Foundation; version 3
of the License only.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License along
with this program; if not, write to the Free Software Foundation, Inc.,
51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

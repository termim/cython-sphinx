{{ fullname | escape | underline }}

.. cython:currentmodule:: {{ module }}

.. cython:autoclass:: {{ objname }}
   :module: {{ module }}

{% block methods %}
{%- if methods %}
.. rubric:: {{ _('Methods') }}

.. cython:autosummary::
{% for item in methods %}
   ~{{ objname }}.{{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block attributes %}
{%- if attributes %}
.. rubric:: {{ _('Attributes') }}

.. cython:autosummary::
{% for item in attributes %}
   ~{{ objname }}.{{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}
